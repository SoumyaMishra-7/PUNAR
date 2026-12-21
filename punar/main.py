import os, re, json, uuid, hashlib, sqlite3, threading, time
from datetime import date
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from cryptography.fernet import Fernet
from fastapi import FastAPI, HTTPException, Header, Depends
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from .tms import TMS, TMSFailure
from .agent import extract, language, opening, say, today

DB=os.getenv("PUNAR_DB","punar.db")
KEY=os.getenv("DATA_KEY")
cipher=Fernet(KEY.encode() if KEY else Fernet.generate_key())
lock=threading.RLock()
stop=threading.Event()

@contextmanager
def db():
    con=sqlite3.connect(DB, timeout=30)
    try:
        with con: yield con
    finally: con.close()

def initialize():
    with db() as con:
        con.execute("CREATE TABLE IF NOT EXISTS conversations (id TEXT PRIMARY KEY, dedupe TEXT UNIQUE, data BLOB NOT NULL)")
def save(c):
    with db() as con:
        con.execute("INSERT INTO conversations VALUES (?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
                    (c["id"],c["dedupe"],cipher.encrypt(json.dumps(c,ensure_ascii=False).encode())))
def load(cid):
    with db() as con: row=con.execute("SELECT data FROM conversations WHERE id=?",(cid,)).fetchone()
    if not row: raise HTTPException(404,"Conversation not found")
    return json.loads(cipher.decrypt(row[0]))
def all_cases():
    with db() as con: rows=con.execute("SELECT data FROM conversations").fetchall()
    result=[]
    for row in rows:
        try: result.append(json.loads(cipher.decrypt(row[0])))
        except Exception: continue
    return result

def audit(c,event,**fields):
    c["timeline"].append({"event":event,"at":time.time(),**fields})
def message(c,sender,text):
    c["messages"].append({"sender":sender,"text":text,"at":time.time()})
    audit(c,"message_"+sender)
def reply(c,text):
    if not text: return {"messages":[]}
    message(c,"agent",text)
    save(c)
    return {"messages":[{"text":text}]}
def with_tms(key):
    return TMS(key)

def start(event,key,shipment=None):
    dedupe=hashlib.sha256((key+":"+str(event.get("ndr_id",event["awb"]))).encode()).hexdigest()
    with lock:
        with db() as con: old=con.execute("SELECT id FROM conversations WHERE dedupe=?",(dedupe,)).fetchone()
        if old: return load(old[0])
        lang=event.get("customer",{}).get("preferred_language") or event.get("language") or "en"
        if lang not in ("en","hinglish","hi","ta"): lang="en"
        c={"id":str(uuid.uuid4()),"dedupe":dedupe,"key":key,"awb":event["awb"],"brand":event.get("brand",""),
           "reason":event["reason_code"],"city":event.get("address",{}).get("city",""),"lang":lang,"status":"CONTACTED",
           "messages":[],"timeline":[],"pending":None,"operations":[],"created":time.time(),"updated":time.time(),"reminded":False}
        existing=all_cases()
        if (shipment or {}).get("opted_out") or any(x["awb"]==c["awb"] and x["key"]==key and x["status"]=="OPTED_OUT" for x in existing):
            c["status"]="OPTED_OUT"
        else: message(c,"agent",opening(c["reason"],lang))
        audit(c,"ndr_received")
        save(c)
        return c

def execute(c,action,payload):
    # Persist before sending, including exact payload and a stable key across retries/restarts.
    op=next((o for o in c["operations"] if o["action"]==action and o["payload"]==payload and o["status"] in ("pending","success")),None)
    if not op:
        op={"id":str(uuid.uuid4()),"action":action,"payload":payload,"status":"pending"}
        c["operations"].append(op)
    if op["status"]=="success": return True
    audit(c,"write_requested",action=action,operation=op["id"])
    if action!="opt-out": c["status"]="PENDING_WRITE"
    save(c)
    t=with_tms(c["key"])
    try:
        t.write(c["awb"],action,payload,op["id"])
    except TMSFailure:
        audit(c,"write_unverified",operation=op["id"])
        save(c)
        return False
    finally: t.close()
    op["status"]="success"
    c["status"]="OPTED_OUT" if action=="opt-out" else "RESOLVED"
    c["resolved_at"]=time.time()
    c["pending"]=None
    audit(c,"write_confirmed",action=action,operation=op["id"])
    save(c)
    return True

def handle(cid,text,operator=False):
    with lock:
        c=load(cid)
        if c["status"]=="OPTED_OUT": return {"messages":[]}
        c["lang"]=language(text,c["lang"])
        lang=c["lang"]
        message(c,"human" if operator else "customer",text)
        c["updated"]=time.time()
        action,payload=extract(text,c["reason"],c["pending"],c["city"])
        if action=="opt-out":
            c["status"]="OPTED_OUT"; c["pending"]=None
            for op in c["operations"]:
                if op["action"]!="opt-out" and op["status"]=="pending": op["status"]="cancelled_unverified"
            save(c)
            execute(c,"opt-out",{})
            return reply(c,say(lang,"opt-out"))
        if c["status"] in ("RESOLVED","CLOSED","PENDING_WRITE") or (c["status"]=="HUMAN" and not operator):
            save(c); return {"messages":[]}
        if operator: save(c); return {"messages":[]}
        if action=="close":
            c["status"]="CLOSED"; c["pending"]=None
            return reply(c,say(lang,"close"))
        if action in ("no_promise","redirect","ask_slot","ask_address"):
            if re.match(r"^(no\b|nahi\b|नहीं|இல்லை)",text.strip(),re.I):
                c["pending"]=None;c["status"]="CONTACTED"
            return reply(c,say(lang,action))
        if action=="confirm":
            p=c["pending"]
            if not p.get("validated"): return reply(c,say(lang,"ask_address" if p["action"]=="address" else "ask_slot"))
            ok=execute(c,p["action"],p["payload"])
            return reply(c,say(lang,"done" if ok else "pending"))
        if action=="reattempt":
            c["pending"]={"action":action,"payload":payload}
            try:
                delta=(date.fromisoformat(payload["date"])-today()).days
                valid=0<=delta<=3 and date.fromisoformat(payload["date"]).weekday()!=6 and payload["slot"] in ("morning","afternoon","evening")
            except (TypeError,ValueError): valid=False
            if not valid:
                c["pending"]["payload"]["date"]=None
                return reply(c,say(lang,"ask_slot"))
        if action=="address":
            c["pending"]={"action":action,"payload":payload}
            if not re.fullmatch(r"\d{6}",payload["pincode"]): return reply(c,say(lang,"bad_pin"))
            if not payload.get("line1") or not payload.get("landmark") or not payload.get("city"): return reply(c,say(lang,"ask_address"))
            t=with_tms(c["key"])
            try:
                if not t.serviceable(payload["pincode"]): return reply(c,say(lang,"bad_pin"))
            except TMSFailure: return reply(c,say(lang,"pending"))
            finally: t.close()
        # Only validated proposals may be confirmed.
        c["pending"]={"action":action,"payload":payload,"validated":True}
        detail={"reattempt":lambda:payload["date"]+" / "+payload["slot"],
                "address":lambda:", ".join(payload[k] for k in ("line1","landmark","city","pincode")),
                "payment-mode":lambda:{"en":"switch to prepaid","hinglish":"online payment","hi":"ऑनलाइन भुगतान","ta":"ஆன்லைன் பணம்"}[lang],
                "rto":lambda:{"en":"return the parcel","hinglish":"parcel wapas bhejna","hi":"पार्सल वापस भेजना","ta":"பார்சலை திருப்பி அனுப்புதல்"}[lang]}[action]()
        c["status"]="AWAITING_CONFIRMATION"
        return reply(c,say(lang,"confirm",detail=detail))

def sweep():
    while not stop.wait(10):
        with lock:
            for c in all_cases():
                now=time.time()
                if c["status"] in ("CONTACTED","AWAITING_CONFIRMATION"):
                    if not c["reminded"] and now-c["updated"]>=int(os.getenv("REMINDER_SECONDS","1800")):
                        message(c,"agent",say(c["lang"],"reminder")); c["reminded"]=True;c["updated"]=now;save(c)
                    elif c["reminded"] and now-c["updated"]>=int(os.getenv("ESCALATE_SECONDS","1800")):
                        c["status"]="HUMAN";audit(c,"escalated_no_reply");save(c)
                elif c["status"] in ("PENDING_WRITE","OPTED_OUT"):
                    op=next((o for o in c["operations"] if o["status"]=="pending" and (c["status"]!="OPTED_OUT" or o["action"]=="opt-out")),None)
                    if op:
                        if execute(c,op["action"],op["payload"]) and op["action"]!="opt-out": reply(c,say(c["lang"],"done"))
def poll():
    key=os.getenv("TMS_API_KEY")
    if not key: return
    while not stop.is_set():
        t=with_tms(key)
        try:
            for event in t.events():
                if stop.is_set(): break
                start(event,key)
        except TMSFailure: pass
        finally: t.close()
        stop.wait(60)

@asynccontextmanager
async def lifespan(app):
    initialize();stop.clear()
    for target in (sweep,poll): threading.Thread(target=target,daemon=True).start()
    yield
    stop.set()

app=FastAPI(title="PUNAR | Delivery Recovery",lifespan=lifespan)
class Start(BaseModel):
    awb:str
    tms_api_key:str
class Text(BaseModel):
    text:str
def eval_enabled():
    if os.getenv("EVAL_ENABLED","false").lower() not in ("true","1","yes"): raise HTTPException(404)
def ops_auth(x_ops_token:str=Header(default="")):
    import hmac
    token=os.getenv("OPS_TOKEN","")
    if not token or not hmac.compare_digest(token,x_ops_token): raise HTTPException(401,"Ops token required")
@app.get("/health")
def health(): return {"status":"ok","persistent_encryption":bool(KEY)}
@app.post("/api/eval/conversations",dependencies=[Depends(eval_enabled)])
def eval_start(data:Start):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}",data.awb): raise HTTPException(400,"Invalid AWB")
    t=with_tms(data.tms_api_key)
    try: event=t.ndr(data.awb); shipment=t.shipment(data.awb) if event else None
    except TMSFailure: raise HTTPException(502,"TMS unavailable")
    finally: t.close()
    if not event: raise HTTPException(404,"NDR not found")
    c=start(event,data.tms_api_key,shipment)
    return {"conversation_id":c["id"],"messages":[{"text":m["text"]} for m in c["messages"] if m["sender"]=="agent"] if c["status"]!="OPTED_OUT" else []}
@app.post("/api/eval/conversations/{cid}/messages",dependencies=[Depends(eval_enabled)])
def eval_message(cid:str,data:Text): return handle(cid,data.text[:4000])
def public(c):
    return {k:c[k] for k in ("id","awb","brand","reason","lang","status","created","updated","messages","timeline")}
@app.get("/api/ops/cases",dependencies=[Depends(ops_auth)])
def cases():
    cs=all_cases(); durations=[c["resolved_at"]-c["created"] for c in cs if c.get("resolved_at")]
    return {"cases":[public(c) for c in cs],"metrics":{"contacted":sum(bool(c["messages"]) for c in cs),"resolved":sum(c["status"]=="RESOLVED" for c in cs),"pending":sum(c["status"]=="PENDING_WRITE" for c in cs),"avg_resolution_seconds":round(sum(durations)/len(durations)) if durations else None,"verified_rescue_percent":None}}
@app.post("/api/ops/{cid}/takeover",dependencies=[Depends(ops_auth)])
def takeover(cid:str):
    with lock:
        c=load(cid)
        if c["status"] in ("OPTED_OUT","PENDING_WRITE","RESOLVED","CLOSED"): raise HTTPException(409,"Case is not available for takeover")
        c["status"]="HUMAN";audit(c,"human_takeover");save(c)
    return {"status":"HUMAN"}
@app.post("/api/ops/{cid}/messages",dependencies=[Depends(ops_auth)])
def human_message(cid:str,data:Text):
    with lock:
        c=load(cid)
        if c["status"]!="HUMAN": raise HTTPException(409,"Takeover required")
        message(c,"human",data.text[:4000]);save(c)
    return {"ok":True}
@app.get("/api/chat/{cid}")
def chat(cid:str):
    c=load(cid)
    return {"messages":c["messages"],"status":c["status"]}
@app.post("/api/chat/{cid}")
def chat_send(cid:str,data:Text): return handle(cid,data.text[:4000])
@app.get("/",response_class=HTMLResponse)
def home():return Path(__file__).with_name("index.html").read_text()
@app.get("/chat/{cid}",response_class=HTMLResponse)
def chat_ui(cid:str):return Path(__file__).with_name("chat.html").read_text()
