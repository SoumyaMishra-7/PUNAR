import os, re, json, uuid, hashlib, sqlite3, threading, time, base64, logging, hmac, secrets
from datetime import date
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from cryptography.fernet import Fernet
from fastapi import FastAPI, HTTPException, Header, Depends, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, Field
from typing import Literal
from .policy import brand_policy
from .metrics import calculate, recovery_candidate, TERMINAL_STATES
from . import voice, auth
from .demo import DemoTMS
from .tms import TMS, TMSFailure, TMSRejected, stats as tms_stats
from .agent import extract, explicit_date, detect_language, opening, say, today
from .quick import choices, LABELS, SLOTS
from .llm import enrich, take_usage, enabled as llm_enabled, diagnostics as llm_diagnostics, probe as llm_probe

DB = os.getenv("PUNAR_DB", "punar.db")
DATABASE_URL = os.getenv("DATABASE_URL", "")
PG_POOL = None
logger = logging.getLogger("punar")
worker_state = {"poll": "not_started", "sweep": "not_started", "carrier": "not_started"}
KEY = os.getenv("DATA_KEY")


def cipher_key():
    if not KEY:
        return Fernet.generate_key()
    try:
        Fernet(KEY.encode())
        return KEY.encode()
    except ValueError:
        return base64.urlsafe_b64encode(hashlib.sha256(KEY.encode()).digest())


cipher = Fernet(cipher_key())
CHAT_SIGNING_KEY = secrets.token_bytes(32) if not KEY else hashlib.sha256(("chat-v1:" + KEY).encode()).digest()
lock = threading.RLock()
case_locks = [threading.RLock() for _ in range(127)]


def case_lock(case):
    identity = case.get("customer_fingerprint") or case["id"]
    return case_locks[
        int(hashlib.sha256(identity.encode()).hexdigest(), 16) % len(case_locks)
    ]


stop = threading.Event()


class PgAdapter:
    def __init__(self, conn):
        self.conn = conn

    def execute(self, sql, args=()):
        return self.conn.execute(
            sql.replace("?", "%s").replace(" BLOB ", " BYTEA "), args
        )


@contextmanager
def db():
    if DATABASE_URL:
        global PG_POOL
        if PG_POOL is None:
            from psycopg_pool import ConnectionPool

            PG_POOL = ConnectionPool(
                DATABASE_URL,
                min_size=1,
                max_size=5,
                kwargs={"connect_timeout": 5},
                open=True,
            )
        with PG_POOL.connection(timeout=5) as con:
            yield PgAdapter(con)
        return
    con = sqlite3.connect(DB, timeout=30)
    try:
        with con:
            yield con
    finally:
        con.close()


def initialize():
    with db() as con:
        auth.init(con)
        con.execute(
            "CREATE TABLE IF NOT EXISTS conversations (id TEXT PRIMARY KEY, dedupe TEXT UNIQUE, data BLOB NOT NULL)"
        )
        con.execute("CREATE TABLE IF NOT EXISTS optouts (fingerprint TEXT PRIMARY KEY)")
        existing = con.execute("SELECT data FROM conversations LIMIT 1").fetchone()
        if existing:
            cipher.decrypt(bytes(existing[0]))


def save(c):
    with db() as con:
        con.execute(
            "INSERT INTO conversations VALUES (?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
            (
                c["id"],
                c["dedupe"],
                cipher.encrypt(json.dumps(c, ensure_ascii=False).encode()),
            ),
        )


def load(cid):
    with db() as con:
        row = con.execute(
            "SELECT data FROM conversations WHERE id=?", (cid,)
        ).fetchone()
    if not row:
        raise HTTPException(404, "Conversation not found")
    return json.loads(cipher.decrypt(bytes(row[0])))


def all_cases():
    with db() as con:
        rows = con.execute("SELECT data FROM conversations").fetchall()
    result = []
    for row in rows:
        try:
            result.append(json.loads(cipher.decrypt(bytes(row[0]))))
        except Exception:
            logger.error("conversation_decryption_failed")
            raise
    return result


def pricing():
    try:
        return (
            float(os.environ["LLM_INPUT_INR_PER_MILLION"]),
            float(os.environ["LLM_OUTPUT_INR_PER_MILLION"]),
        )
    except (KeyError, ValueError):
        return None


def account_usage(c, source):
    usage = take_usage()
    if usage:
        values = (usage.get("input_tokens"), usage.get("output_tokens"))
        if all(isinstance(x, int) and x >= 0 for x in values):
            c["llm_input_tokens"] = c.get("llm_input_tokens", 0) + values[0]
            c["llm_output_tokens"] = c.get("llm_output_tokens", 0) + values[1]
        if (
            pricing()
            and all(isinstance(x, int) and x >= 0 for x in values)
            and c.get("known_cost_inr") is not None
        ):
            c["known_cost_inr"] += (
                sum(x * y for x, y in zip(values, pricing())) / 1_000_000
            )
        else:
            c["known_cost_inr"] = None
    elif source in ("fallback", "invalid"):
        c["known_cost_inr"] = None


def audit(c, event, **fields):
    c["timeline"].append({"event": event, "at": time.time(), **fields})


def message(c, sender, text):
    c["messages"].append({"sender": sender, "text": text, "at": time.time()})
    audit(c, "message_" + sender)


def reply(c, text):
    if not text:
        return {"messages": []}
    message(c, "agent", text)
    save(c)
    return {"messages": [{"text": text}]}


def with_tms(key):
    return DemoTMS() if key.startswith("demo:") else TMS(key)


def optout_fingerprint(event, key):
    import hmac

    phone = re.sub(r"\D", "", str(event.get("customer", {}).get("phone") or ""))
    if len(phone) < 8:
        return ""
    return hmac.new(key.encode(), phone[-10:].encode(), hashlib.sha256).hexdigest()


def is_opted_out(fingerprint):
    if not fingerprint:
        return False
    with db() as con:
        return bool(
            con.execute(
                "SELECT fingerprint FROM optouts WHERE fingerprint=?", (fingerprint,)
            ).fetchone()
        )


def record_optout(fingerprint):
    if fingerprint:
        with db() as con:
            con.execute(
                "INSERT INTO optouts VALUES (?) ON CONFLICT(fingerprint) DO NOTHING",
                (fingerprint,),
            )


def start(event, key, shipment=None):
    dedupe = hashlib.sha256(
        (key + ":" + str(event.get("ndr_id", event["awb"]))).encode()
    ).hexdigest()
    with lock:
        with db() as con:
            old = con.execute(
                "SELECT id FROM conversations WHERE dedupe=?", (dedupe,)
            ).fetchone()
        if old:
            c = load(old[0])
            if is_opted_out(c.get("customer_fingerprint", "")):
                c["status"] = "OPTED_OUT"
                c["pending"] = None
                save(c)
            return c
        lang = (
            event.get("customer", {}).get("preferred_language")
            or event.get("language")
            or "en"
        )
        if lang not in ("en", "hinglish", "hi", "ta"):
            lang = "en"
        policy = brand_policy(event.get("brand", ""))
        if lang not in policy["languages"]:
            lang = next(iter(policy["languages"]), "en")
        c = {
            "id": str(uuid.uuid4()),
            "dedupe": dedupe,
            "key": key,
            "awb": event["awb"],
            "brand": event.get("brand", ""),
            "customer_fingerprint": optout_fingerprint(event, key),
            "reason": event["reason_code"],
            "city": event.get("address", {}).get("city", ""),
            "lang": lang,
            "language_source": "auto",
            "language_uncertain": not bool(event.get("customer", {}).get("preferred_language") or event.get("language")),
            "status": "CONTACTED",
            "known_cost_inr": 0.0 if pricing() else None,
            "messages": [],
            "timeline": [],
            "pending": None,
            "operations": [],
            "created": time.time(),
            "updated": time.time(),
            "reminded": False,
        }
        if (shipment or {}).get("opted_out") or is_opted_out(c["customer_fingerprint"]):
            c["status"] = "OPTED_OUT"
        else:
            greeting = opening(c["reason"], lang)
            if policy["tone"] == "warm":
                greeting = {
                    "en": "Hello! ",
                    "hinglish": "Namaste! ",
                    "hi": "नमस्ते! ",
                    "ta": "வணக்கம்! ",
                }[lang] + greeting
            message(c, "agent", greeting)
        audit(c, "ndr_received")
        save(c)
        return c


def valid_delivery_date(value):
    try:
        day = date.fromisoformat(value)
        return 0 <= (day - today()).days <= 3 and day.weekday() != 6
    except (TypeError, ValueError):
        return False


def escalation_text(lang):
    return {
        "en": "I have handed this to our operations team.",
        "hinglish": "Aapki request operations team ko de di hai.",
        "hi": "आपका अनुरोध हमारी टीम को भेज दिया गया है।",
        "ta": "உங்கள் கோரிக்கை எங்கள் குழுவிற்கு அனுப்பப்பட்டுள்ளது.",
    }[lang]


def success_text(lang, action):
    if action == "payment-mode":
        return {
            "en": "The carrier has requested prepaid payment and sent the payment link. Payment is still pending.",
            "hinglish": "Carrier ne prepaid payment link bhej diya hai. Payment abhi pending hai.",
            "hi": "कैरियर ने ऑनलाइन भुगतान लिंक भेज दिया है। भुगतान अभी बाकी है।",
            "ta": "விநியோக நிறுவனம் ஆன்லைன் கட்டண இணைப்பை அனுப்பியுள்ளது. கட்டணம் இன்னும் நிலுவையில் உள்ளது.",
        }[lang]
    return say(lang, "done")


def execute(c, action, payload):
    # Persist before sending, including exact payload and a stable key across retries/restarts.
    op = next(
        (
            o
            for o in c["operations"]
            if o["action"] == action
            and o["payload"] == payload
            and o["status"] in ("pending", "success")
        ),
        None,
    )
    if not op:
        op = {
            "id": str(uuid.uuid4()),
            "action": action,
            "payload": payload,
            "status": "pending",
        }
        c["operations"].append(op)
    if op["status"] == "success":
        return True
    audit(c, "write_requested", action=action, operation=op["id"])
    if action != "opt-out":
        c["status"] = "PENDING_WRITE"
    save(c)
    t = with_tms(c["key"])
    try:
        carrier = t.write(c["awb"], action, payload, op["id"])
        if isinstance(carrier, dict) and isinstance(carrier.get("status"), str):
            c["carrier_status"] = carrier["status"]
            c["carrier_checked_at"] = time.time()
    except TMSRejected:
        op["status"] = "rejected"
        if action != "opt-out":
            c["status"] = "HUMAN"
        audit(c, "write_rejected", operation=op["id"])
        save(c)
        return False
    except TMSFailure:
        audit(c, "write_unverified", operation=op["id"])
        save(c)
        return False
    finally:
        t.close()
    op["status"] = "success"
    c["status"] = "OPTED_OUT" if action == "opt-out" else "RESOLVED"
    c["resolved_at"] = time.time()
    c["pending"] = None
    audit(c, "write_confirmed", action=action, operation=op["id"])
    save(c)
    return True


def confirmation_text(lang, action, payload):
    detail = {
        "reattempt": lambda: payload["date"] + " / " + LABELS[lang][payload["slot"]],
        "address": lambda: ", ".join(
            payload[k] for k in ("line1", "landmark", "city", "pincode")
        ),
        "payment-mode": lambda: {
            "en": "switch to prepaid",
            "hinglish": "online payment",
            "hi": "ऑनलाइन भुगतान",
            "ta": "ஆன்லைன் பணம்",
        }[lang],
        "rto": lambda: {
            "en": "return the parcel",
            "hinglish": "parcel wapas bhejna",
            "hi": "पार्सल वापस भेजना",
            "ta": "பார்சலை திருப்பி அனுப்புதல்",
        }[lang],
    }[action]()
    return say(lang, "confirm", detail=detail)


def handle(cid, text, operator=False, guided=None):
    with case_lock(load(cid)):
        c = load(cid)
        if c["status"] == "OPTED_OUT" or is_opted_out(
            c.get("customer_fingerprint", "")
        ):
            return {"messages": []}
        if not guided and not operator and c.get("language_source", "auto") != "manual":
            detected = detect_language(text)
            if detected in brand_policy(c["brand"])["languages"]:
                if c["lang"] != detected:
                    c["lang"] = detected
                    audit(c, "language_detected", language=detected)
                c["language_uncertain"] = False
            elif len(text.split()) >= 2:
                c["language_uncertain"] = True
        lang = c["lang"]
        message(c, "human" if operator else "customer", text)
        c["updated"] = time.time()
        action, payload = guided if guided else extract(text, c["reason"], c["pending"], c["city"])
        if action == "opt-out":
            c["status"] = "OPTED_OUT"
            c["pending"] = None
            record_optout(c.get("customer_fingerprint", ""))
            for op in c["operations"]:
                if op["action"] != "opt-out" and op["status"] == "pending":
                    op["status"] = "cancelled_unverified"
            save(c)
            execute(c, "opt-out", {})
            return reply(c, say(lang, "opt-out"))
        if c["status"] in ("RESOLVED", "CLOSED", "PENDING_WRITE") or (
            c["status"] == "HUMAN" and not operator
        ):
            save(c)
            return {"messages": []}
        if operator:
            save(c)
            return {"messages": []}
        if guided:
            source = "quick_reply"
        elif c["key"].startswith("demo:") or (action == "reattempt" and explicit_date(text)[0]):
            source = "rules"  # never let a model replace explicit or invalid dates
        else:
            try:
                action, payload, source = enrich(text, c["reason"], lang, action, payload)
            except Exception:
                # Provider bugs must not silence an otherwise safe deterministic response.
                source = "fallback"
                logger.warning("llm_interpretation_failed")
        account_usage(c, source)
        audit(c, "intent_classified", source=source, intent=action)
        if action == "human":
            c["status"] = "HUMAN"
            c["pending"] = None
            audit(c, "escalated_customer_request")
            return reply(
                c,
                {
                    "en": "I have handed this to our operations team.",
                    "hinglish": "Aapki request operations team ko de di hai.",
                    "hi": "आपका अनुरोध हमारी टीम को भेज दिया गया है।",
                    "ta": "உங்கள் கோரிக்கை எங்கள் குழுவிற்கு அனுப்பப்பட்டுள்ளது.",
                }[lang],
            )
        if action == "decline":
            c["pending"] = None
            c["status"] = "CONTACTED"
            return reply(c, opening(c["reason"], lang))
        if action == "close":
            c["status"] = "CLOSED"
            c["pending"] = None
            return reply(c, say(lang, "close"))
        if action in ("no_promise", "redirect", "ask_slot", "ask_address"):
            if re.match(r"^(no\b|nahi\b|नहीं|இல்லை)", text.strip(), re.I):
                c["pending"] = None
                c["status"] = "CONTACTED"
            return reply(c, say(lang, action))
        if action == "confirm":
            p = c["pending"]
            if p and p["action"] not in brand_policy(c["brand"])["allowed_actions"]:
                c["status"] = "HUMAN"
                c["pending"] = None
                audit(c, "brand_policy_escalation")
                return reply(c, escalation_text(lang))
            if not p or not p.get("validated"):
                return reply(
                    c,
                    say(
                        lang, "ask_address" if p and p["action"] == "address" else "ask_slot"
                    ),
                )
            if p["action"] == "reattempt":
                day = date.fromisoformat(p["payload"]["date"])
                if not 0 <= (day - today()).days <= 3 or day.weekday() == 6:
                    c["pending"] = None
                    c["status"] = "CONTACTED"
                    return reply(c, say(lang, "ask_slot"))
            ok = execute(c, p["action"], p["payload"])
            if not ok and c["status"] == "HUMAN":
                return reply(
                    c,
                    {
                        "en": "The carrier rejected this request. Our operations team will review it.",
                        "hinglish": "Carrier ne request accept nahi ki. Ops team review karegi.",
                        "hi": "कैरियर ने अनुरोध स्वीकार नहीं किया। हमारी टीम इसकी जाँच करेगी।",
                        "ta": "விநியோக நிறுவனம் கோரிக்கையை ஏற்கவில்லை. எங்கள் குழு சரிபார்க்கும்.",
                    }[lang],
                )
            return reply(
                c, success_text(lang, p["action"]) if ok else say(lang, "pending")
            )
        if (
            action in ("reattempt", "address", "payment-mode", "rto")
            and action not in brand_policy(c["brand"])["allowed_actions"]
        ):
            c["status"] = "HUMAN"
            c["pending"] = None
            audit(c, "brand_policy_escalation")
            return reply(c, escalation_text(lang))
        if action == "reattempt":
            c["status"] = "CONTACTED"
            c["pending"] = {"action": action, "payload": payload}
            try:
                delta = (date.fromisoformat(payload["date"]) - today()).days
                valid = (
                    0 <= delta <= 3
                    and date.fromisoformat(payload["date"]).weekday() != 6
                    and payload["slot"] in ("morning", "afternoon", "evening")
                )
            except (TypeError, ValueError):
                valid = False
            if not valid:
                if not valid_delivery_date(payload.get("date")):
                    c["pending"]["payload"]["date"] = None
                return reply(c, say(lang, "ask_slot"))
        if action == "address":
            c["status"] = "CONTACTED"
            c["pending"] = {"action": action, "payload": payload}
            if not payload.get("pincode"):
                return reply(c, say(lang, "ask_address"))
            if not re.fullmatch(r"\d{6}", payload["pincode"]):
                return reply(c, say(lang, "bad_pin"))
            if (
                not payload.get("line1")
                or not payload.get("landmark")
                or not payload.get("city")
            ):
                return reply(c, say(lang, "ask_address"))
            t = with_tms(c["key"])
            try:
                if not t.serviceable(payload["pincode"]):
                    return reply(c, say(lang, "bad_pin"))
            except TMSFailure:
                return reply(c, say(lang, "pending"))
            finally:
                t.close()
        # Only validated proposals may be confirmed.
        c["pending"] = {"action": action, "payload": payload, "validated": True}
        c["status"] = "AWAITING_CONFIRMATION"
        return reply(c, confirmation_text(lang, action, payload))


def sweep_once():
    for snapshot in all_cases():
        if snapshot["key"].startswith("demo:guest-") and snapshot["created"] < time.time() - 86400:
            with db() as con:
                con.execute("DELETE FROM conversations WHERE id=?", (snapshot["id"],))
            continue
        active = snapshot["status"] in ("CONTACTED", "AWAITING_CONFIRMATION")
        due = int(
            os.getenv("ESCALATE_SECONDS", "1800")
            if snapshot["reminded"]
            else os.getenv("REMINDER_SECONDS", "1800")
        )
        has_pending = any(op["status"] == "pending" for op in snapshot["operations"])
        if not (active and time.time() - snapshot["updated"] >= due or has_pending):
            continue
        with case_lock(snapshot):
            c = load(snapshot["id"])
            now = time.time()
            if c["status"] != "OPTED_OUT" and is_opted_out(
                c.get("customer_fingerprint", "")
            ):
                c["status"] = "OPTED_OUT"
                c["pending"] = None
                for op in c["operations"]:
                    if op["action"] != "opt-out" and op["status"] == "pending":
                        op["status"] = "cancelled_unverified"
                save(c)
                continue
            if c["status"] in ("CONTACTED", "AWAITING_CONFIRMATION"):
                if not c["reminded"] and now - c["updated"] >= int(
                    os.getenv("REMINDER_SECONDS", "1800")
                ):
                    message(c, "agent", say(c["lang"], "reminder"))
                    c["reminded"] = True
                    c["updated"] = now
                    save(c)
                elif c["reminded"] and now - c["updated"] >= int(
                    os.getenv("ESCALATE_SECONDS", "1800")
                ):
                    if (
                        c.get("voice_opt_in")
                        and not c.get("voice_attempted")
                        and voice.enabled()
                        and not any(m["sender"] == "customer" for m in c["messages"])
                    ):
                        c["voice_attempted"] = True
                        audit(c, "voice_attempt_reserved")
                        save(c)
                        c["voice_result"] = voice.place_test_call(c["lang"])
                        audit(c, "voice_fallback", result=c["voice_result"])
                    c["status"] = "HUMAN"
                    audit(c, "escalated_no_reply")
                    save(c)
            elif c["status"] in ("PENDING_WRITE", "OPTED_OUT"):
                op = next(
                    (
                        o
                        for o in c["operations"]
                        if o["status"] == "pending"
                        and (c["status"] != "OPTED_OUT" or o["action"] == "opt-out")
                    ),
                    None,
                )
                if op:
                    if (
                        execute(c, op["action"], op["payload"])
                        and op["action"] != "opt-out"
                    ):
                        reply(c, success_text(c["lang"], op["action"]))


def sweep():
    while not stop.wait(10):
        try:
            sweep_once()
            worker_state["sweep"] = "ok"
        except Exception:
            worker_state["sweep"] = "error"
            logger.warning("sweep_failed")


def poll():
    key = os.getenv("TMS_API_KEY")
    if not key:
        worker_state["poll"] = "disabled"
        return
    while not stop.is_set():
        t = with_tms(key)
        try:
            for event in t.events():
                if stop.is_set():
                    break
                start(event, key)
            worker_state["poll"] = "ok"
        except Exception:
            worker_state["poll"] = "error"
            logger.warning("poll_failed")
        finally:
            t.close()
        stop.wait(60)


def check_carrier(c, source):
    """Read only; never converts an uncertain action into a successful write."""
    t = with_tms(c["key"])
    try:
        shipment = t.shipment(c["awb"])
        status = shipment.get("status")
        if not isinstance(status, str) or not status:
            raise TMSFailure("Carrier status unavailable")
        c["carrier_status"] = status
        c["carrier_checked_at"] = time.time()
        audit(c, "carrier_status_checked", status=status, source=source)
        save(c)
        return status
    finally:
        t.close()


def reconcile_carrier_once(key, limit=5, interval=1800):
    """Bounded background read-back for the configured ops tenant only."""
    now = time.time()
    def eligible(c):
        return (c["key"] == key and recovery_candidate(c)
                and c["status"] == "RESOLVED"
                and (c.get("carrier_status") or "").upper() not in TERMINAL_STATES
                and now - max(c.get("carrier_checked_at") or 0, c.get("carrier_check_attempt_at") or 0) >= interval)
    due = sorted((c for c in all_cases() if eligible(c)),
                 key=lambda c: max(c.get("carrier_checked_at") or 0, c.get("carrier_check_attempt_at") or 0))
    checked = failed = 0
    for snapshot in due[:limit]:
        if stop.is_set():
            break
        with case_lock(snapshot):
            c = load(snapshot["id"])
            if not eligible(c):
                continue
            c["carrier_check_attempt_at"] = time.time()
            save(c)
            try:
                check_carrier(c, "background")
                checked += 1
            except TMSFailure:
                failed += 1
                audit(c, "carrier_check_failed", source="background")
                save(c)
    return checked, failed


def carrier_worker():
    key = os.getenv("TMS_API_KEY")
    if not key:
        worker_state["carrier"] = "disabled"
        return
    # Let initial ingestion proceed first; share the existing TMS limiter.
    worker_state["carrier"] = "waiting"
    while not stop.wait(120):
        try:
            _, failed = reconcile_carrier_once(key)
            worker_state["carrier"] = "degraded" if failed else "ok"
        except Exception:
            worker_state["carrier"] = "error"
            logger.warning("carrier_reconcile_failed")


@asynccontextmanager
async def lifespan(app):
    initialize()
    stop.clear()
    for target in (sweep, poll, carrier_worker):
        threading.Thread(target=target, daemon=True).start()
    if llm_enabled() and KEY and DATABASE_URL:
        threading.Thread(target=llm_probe, daemon=True).start()
    yield
    stop.set()


app = FastAPI(title="PUNAR | Delivery Recovery", lifespan=lifespan)

@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    return JSONResponse({"detail": "Invalid request fields."}, status_code=422)


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    if request.url.path.startswith(("/api/", "/chat/", "/ops", "/login")):
        response.headers["Cache-Control"] = "no-store"
    return response



class Start(BaseModel):
    awb: str
    tms_api_key: str = Field(min_length=1, max_length=1024)


class Text(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


def eval_enabled():
    if os.getenv("EVAL_ENABLED", "false").lower() not in ("true", "1", "yes"):
        raise HTTPException(404)


def ops_auth(request: Request, x_ops_token: str = Header(default="")):
    if request.method != "GET":
        auth.same_origin(request)
    # Explicit opt-in for local legacy automation; disabled by default on deployment.
    token = os.getenv("OPS_TOKEN", "")
    if os.getenv("ALLOW_LEGACY_OPS_TOKEN") == "true" and token and hmac.compare_digest(token, x_ops_token):
        return {"uid": "legacy", "workspace": "pilot", "role": "admin"}
    return auth.session(db, request)


def workspace_key(session):
    if session["workspace"] == "pilot":
        return os.getenv("TMS_API_KEY", "")
    return "demo:" + session["workspace"]


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)
    invite: str = Field(default="", max_length=128)


class EmailInput(BaseModel):
    email: str = Field(min_length=3, max_length=254)


def auth_result(request, uid, workspace, role, seconds):
    response = JSONResponse({"ok": True, "role": role, "workspace": "Pilot operations" if workspace == "pilot" else "Sandbox workspace"})
    auth.revoke(db, request, response)
    auth.issue(db, response, uid, workspace, role, seconds)
    return response


@app.get("/api/auth/config")
def auth_config():
    return {"firebase_configured": auth.firebase_configured()}


@app.post("/api/auth/register")
def register_account(request: Request, data: Credentials):
    auth.same_origin(request)
    auth.rate(request, "register", 8, 3600)
    if len(data.password) < 12:
        raise HTTPException(422, "Choose at least 12 characters.")
    auth.register(data.email.strip(), data.password)
    return {"ok": True, "message": "Check your email, then sign in."}


@app.post("/api/auth/login")
def login_account(request: Request, data: Credentials):
    auth.same_origin(request)
    auth.rate(request, "login", 12)
    identity = auth.login(data.email.strip(), data.password)
    workspace, role = auth.member(db, identity, data.invite)
    return auth_result(request, identity["uid"], workspace, role, auth.SESSION_SECONDS)


@app.post("/api/auth/reset")
def reset_password(request: Request, data: EmailInput):
    auth.same_origin(request)
    auth.rate(request, "reset", 5, 3600)
    try:
        auth.firebase_call("sendOobCode", {"requestType": "PASSWORD_RESET", "email": data.email.strip()})
    except HTTPException as e:
        if e.status_code == 503:
            raise
    return {"ok": True, "message": "If your account exists, a reset email will arrive."}


@app.post("/api/auth/demo")
def guest_session(request: Request):
    auth.same_origin(request)
    auth.rate(request, "demo", 15, 3600)
    uid = "guest-" + secrets.token_hex(16)
    for reason, language in (("CUSTOMER_NOT_REACHABLE", "en"), ("ADDRESS_ISSUE", "hinglish"), ("COD_NOT_READY", "ta")):
        event = DemoTMS().request("POST", "/v1/sandbox/ndr", {"reason_code": reason, "language": language})
        start(event, "demo:" + uid)
    return auth_result(request, uid, uid, "guest", auth.DEMO_SECONDS)


@app.get("/api/auth/session")
def current_session(session=Depends(ops_auth)):
    return {"workspace": "Dellivery pilot" if session["workspace"] == "pilot" else "Isolated simulation",
            "role": session["role"], "simulated": session["workspace"] != "pilot"}


@app.post("/api/auth/logout")
def logout_account(request: Request):
    auth.same_origin(request)
    response = JSONResponse({"ok": True})
    auth.revoke(db, request, response)
    return response


@app.post("/api/auth/invite")
def invite_member(data: EmailInput, request: Request, session=Depends(ops_auth)):
    if session["role"] != "admin":
        raise HTTPException(403, "Administrator access required.")
    auth.rate(request, "invite", 15, 3600)
    invite = secrets.token_urlsafe(32)
    with db() as con:
        con.execute("DELETE FROM workspace_invites WHERE expires <= ?", (int(time.time()),))
        con.execute("INSERT INTO workspace_invites VALUES (?,?,?,?)", (auth.digest(invite), session["workspace"], data.email.strip().casefold(), int(time.time()) + 86400))
    return {"invite": invite, "expires_in": 86400}


@app.post("/api/auth/team/remove")
def remove_member(data: EmailInput, session=Depends(ops_auth)):
    if session["role"] != "admin":
        raise HTTPException(403, "Administrator access required.")
    with db() as con:
        row = con.execute("SELECT uid FROM workspace_members WHERE workspace=? AND email=? AND role='operator'", (session["workspace"], data.email.strip().casefold())).fetchone()
        if not row:
            raise HTTPException(404, "Operator not found.")
        con.execute("DELETE FROM web_sessions WHERE uid=?", (row[0],))
        con.execute("DELETE FROM workspace_members WHERE uid=?", (row[0],))
    return {"ok": True}


@app.get("/api/auth/team")
def team_members(session=Depends(ops_auth)):
    if session["role"] != "admin":
        raise HTTPException(403, "Administrator access required.")
    with db() as con:
        rows = con.execute("SELECT email,role FROM workspace_members WHERE workspace=?", (session["workspace"],)).fetchall()
    return {"members": [{"email": r[0], "role": r[1]} for r in rows]}


def chat_token(cid, lifetime=3600):
    expires = str(int(time.time()) + lifetime)
    signature = hmac.new(CHAT_SIGNING_KEY, (cid + ":" + expires).encode(), hashlib.sha256).hexdigest()
    return expires + "." + signature


def customer_auth(cid: str, request: Request, x_chat_token: str = Header(default="")):
    if request.method != "GET":
        auth.same_origin(request)
    if len(x_chat_token) > 120:
        raise HTTPException(404, "Conversation not found or link expired.")
    expires, _, signature = x_chat_token.partition(".")
    if expires.isdigit() and len(expires) <= 12 and int(expires) >= time.time():
        expected = hmac.new(CHAT_SIGNING_KEY, (cid + ":" + expires).encode(), hashlib.sha256).hexdigest()
        if hmac.compare_digest(signature, expected):
            auth.rate(request, "customer", 120)
            return
    raise HTTPException(404, "Conversation not found or link expired.")


def chat_url(cid):
    return "/chat/" + cid + "#" + chat_token(cid)


@app.head("/health", include_in_schema=False)
@app.get("/health")
def health():
    try:
        with db() as con:
            con.execute("SELECT 1").fetchone()
    except Exception:
        raise HTTPException(503, "Storage unavailable")
    return {
        "status": "ok",
        "persistent_encryption": bool(KEY),
        "llm_configured": llm_enabled(),
        "persistent_database": bool(DATABASE_URL),
        "llm_probe": llm_diagnostics()["probe"]["status"],
    }


@app.post("/api/eval/conversations", dependencies=[Depends(eval_enabled)])
def eval_start(data: Start):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", data.awb):
        raise HTTPException(400, "Invalid AWB")
    if data.tms_api_key.startswith("demo:") or (data.tms_api_key == os.getenv("TMS_API_KEY") and os.getenv("ALLOW_LEGACY_OPS_TOKEN") != "true"):
        raise HTTPException(403, "Use an independent evaluation tenant.")
    t = with_tms(data.tms_api_key)
    try:
        event = t.ndr(data.awb)
        shipment = t.shipment(data.awb) if event else None
    except TMSFailure:
        raise HTTPException(502, "TMS unavailable")
    finally:
        t.close()
    if not event:
        raise HTTPException(404, "NDR not found")
    c = start(event, data.tms_api_key, shipment)
    with db() as con:
        con.execute("INSERT INTO eval_grants VALUES (?) ON CONFLICT(cid) DO NOTHING", (c["id"],))
    return {
        "conversation_id": c["id"],
        "messages": (
            [{"text": m["text"]} for m in c["messages"] if m["sender"] == "agent"]
            if c["status"] != "OPTED_OUT"
            else []
        ),
    }


@app.post(
    "/api/eval/conversations/{cid}/messages", dependencies=[Depends(eval_enabled)]
)
def eval_message(cid: str, data: Text):
    with db() as con:
        grant = con.execute("SELECT cid FROM eval_grants WHERE cid=?", (cid,)).fetchone()
    if not grant:
        raise HTTPException(404, "Conversation not found")
    return handle(cid, data.text[:4000])


def public(c, summary=False):
    result = {
        **{
            k: c[k]
            for k in (
                "id",
                "awb",
                "brand",
                "reason",
                "lang",
                "status",
                "created",
                "updated",
                "messages",
                "timeline",
            )
        },
        "carrier_status": c.get("carrier_status"),
        "resolved_at": c.get("resolved_at"),
        "carrier_checked_at": c.get("carrier_checked_at"),
        "operation_status": [
            {"action": o["action"], "status": o["status"]} for o in c["operations"]
        ],
    }
    if summary:
        result.pop("messages", None)
        result.pop("timeline", None)
    return result


@app.get("/api/ops/cases")
def cases(summary: bool = False, selected: str = "", session=Depends(ops_auth)):
    # Keep the original response for API callers; the console requests compact rows.
    cs = ops_cases(session)
    return {"cases": [public(c, summary=summary and c["id"] != selected) for c in cs], "metrics": calculate(cs)}


def ops_cases(session):
    key = workspace_key(session)
    return [c for c in all_cases() if key and c["key"] == key]


def ops_case(cid, session):
    c = load(cid)
    key = workspace_key(session)
    if not key or c["key"] != key:
        raise HTTPException(404, "Conversation not found")
    return c


@app.get("/api/ops/{cid}/chat-link")
def issue_chat_link(cid: str, session=Depends(ops_auth)):
    ops_case(cid, session)
    return {"chat_url": chat_url(cid)}


@app.get("/api/ops/diagnostics")
def diagnostics(session=Depends(ops_auth)):
    if session["workspace"] != "pilot":
        return {"workers": {"poll": "simulated", "sweep": "active", "carrier": "simulated"}, "tms": {}, "llm_configured": False, "voice_test_configured": False, "llm": {}}
    return {
        "workers": dict(worker_state),
        "tms": tms_stats(),
        "llm_configured": llm_enabled(),
        "voice_test_configured": voice.enabled(),
        "llm": llm_diagnostics(),
    }


@app.get("/api/ops/config")
def ops_config(session=Depends(ops_auth)):
    return {
        "sandbox_configured": bool(workspace_key(session)),
        "simulated": session["workspace"] != "pilot",
        "llm_configured": session["workspace"] == "pilot" and llm_enabled(),
        "voice_test_configured": session["workspace"] == "pilot" and voice.enabled(),
        "brand_policies": {c["brand"]: brand_policy(c["brand"]) for c in ops_cases(session)},
    }


class DemoCase(BaseModel):
    reason: Literal[
        "CUSTOMER_NOT_REACHABLE",
        "ADDRESS_ISSUE",
        "FUTURE_DELIVERY_REQUESTED",
        "CUSTOMER_REFUSED",
        "COD_NOT_READY",
    ]
    language: Literal["en", "hinglish", "hi", "ta"] = "en"
    voice_opt_in: bool = False


@app.post("/api/ops/demo")
def demo_case(data: DemoCase, request: Request, session=Depends(ops_auth)):
    key = workspace_key(session)
    if session["workspace"] != "pilot":
        auth.rate(request, "demo-case", 20, 3600)
        if len(ops_cases(session)) >= 10:
            raise HTTPException(429, "Workspace simulation limit reached (10 cases).")
    if not key:
        raise HTTPException(409, "Configure a dedicated sandbox TMS key")
    t = with_tms(key)
    try:
        event = t.request(
            "POST",
            "/v1/sandbox/ndr",
            {
                "reason_code": data.reason,
                "language": data.language,
                "customer_name": "PUNAR demo",
            },
            str(uuid.uuid4()),
        )
        c = start(event, key)
        if session["workspace"] == "pilot" and data.voice_opt_in and voice.enabled():
            with case_lock(c):
                c = load(c["id"])
                c["voice_opt_in"] = True
                audit(c, "voice_test_consent")
                save(c)
        return {"id": c["id"], "chat_url": chat_url(c["id"])}
    except TMSFailure:
        raise HTTPException(502, "Sandbox could not create an NDR")
    finally:
        t.close()


@app.post("/api/ops/{cid}/refresh-carrier")
def refresh_carrier(cid: str, session=Depends(ops_auth)):
    c = ops_case(cid, session)
    with case_lock(c):
        c = ops_case(cid, session)
        try:
            return {"carrier_status": check_carrier(c, "operator")}
        except TMSFailure:
            raise HTTPException(502, "Carrier status unavailable")


@app.post("/api/ops/{cid}/takeover")
def takeover(cid: str, session=Depends(ops_auth)):
    with case_lock(ops_case(cid, session)):
        c = ops_case(cid, session)
        if c["status"] in ("OPTED_OUT", "PENDING_WRITE", "RESOLVED", "CLOSED"):
            raise HTTPException(409, "Case is not available for takeover")
        c["status"] = "HUMAN"
        c["pending"] = None
        audit(c, "human_takeover")
        save(c)
    return {"status": "HUMAN"}


@app.post("/api/ops/{cid}/resume")
def resume(cid: str, session=Depends(ops_auth)):
    with case_lock(ops_case(cid, session)):
        c = ops_case(cid, session)
        if c["status"] != "HUMAN" or is_opted_out(c.get("customer_fingerprint", "")):
            raise HTTPException(409, "Cannot resume this case")
        c["status"] = "CONTACTED"
        c["pending"] = None
        c["updated"] = time.time()
        audit(c, "agent_resumed")
        save(c)
    return {"status": "CONTACTED"}


@app.post("/api/ops/{cid}/messages")
def human_message(cid: str, data: Text, session=Depends(ops_auth)):
    with case_lock(ops_case(cid, session)):
        c = ops_case(cid, session)
        if c["status"] != "HUMAN" or is_opted_out(c.get("customer_fingerprint", "")):
            raise HTTPException(409, "Takeover required or customer opted out")
        message(c, "human", data.text[:4000])
        save(c)
    return {"ok": True}


def chat_snapshot(c):
    return {"messages": c["messages"], "status": c["status"], "controls": choices(c, today())}


@app.get("/api/chat/{cid}", dependencies=[Depends(customer_auth)])
def chat(cid: str):
    return JSONResponse(chat_snapshot(load(cid)), headers={"Cache-Control": "no-store"})


class CustomerLanguage(BaseModel):
    language: Literal["auto", "en", "hinglish", "hi", "ta"]
    revision: str = Field(max_length=150)


@app.post("/api/chat/{cid}/language", dependencies=[Depends(customer_auth)])
def chat_language(cid: str, data: CustomerLanguage):
    with case_lock(load(cid)):
        c = load(cid)
        if c["status"] not in ("CONTACTED", "AWAITING_CONFIRMATION", "HUMAN") or is_opted_out(c.get("customer_fingerprint", "")):
            raise HTTPException(409, "Conversation is not active")
        if data.revision != choices(c, today())["revision"]:
            raise HTTPException(409, "Conversation changed; refresh and choose again.")
        allowed = brand_policy(c["brand"])["languages"]
        if data.language != "auto" and data.language not in allowed:
            raise HTTPException(422, "Language unavailable for this brand")
        old = c["lang"]
        c["language_source"] = "auto" if data.language == "auto" else "manual"
        if data.language != "auto":
            c["lang"] = data.language
        c["language_uncertain"] = False
        c["updated"] = time.time()
        audit(c, "language_preference", language=c["lang"], source=c["language_source"])
        # Never change the pending action or emit an agent message during human takeover.
        if old != c["lang"] and c["status"] != "HUMAN":
            p = c.get("pending") or {}
            prompt = (confirmation_text(c["lang"], p["action"], p["payload"])
                      if c["status"] == "AWAITING_CONFIRMATION" and p.get("validated")
                      else opening(c["reason"], c["lang"]))
            message(c, "agent", prompt)
        save(c)
        return {"conversation": chat_snapshot(c)}


class CustomerChoice(BaseModel):
    choice: Literal["schedule", "address", "payment", "return", "human", "confirm", "change"]
    revision: str = Field(max_length=150)
    date: str = Field(default="", max_length=10)
    slot: str = Field(default="", max_length=12)
    line1: str = Field(default="", max_length=400)
    landmark: str = Field(default="", max_length=200)
    pincode: str = Field(default="", max_length=12)
    city: str = Field(default="", max_length=100)


@app.post("/api/chat/{cid}/choices", dependencies=[Depends(customer_auth)])
def chat_choice(cid: str, data: CustomerChoice):
    with case_lock(load(cid)):
        c = load(cid)
        controls = choices(c, today())
        if data.revision != controls["revision"] or data.choice not in {b["id"] for b in controls["buttons"]}:
            raise HTTPException(409, "Conversation changed; refresh and choose again.")
        labels = controls["labels"]
        i = data.choice
        text = labels[i]
        if i == "schedule":
            if data.date not in controls["dates"] or data.slot not in SLOTS or not valid_delivery_date(data.date):
                raise HTTPException(422, labels["invalid"])
            payload = {"date": data.date, "slot": data.slot, "note": "Customer requested delivery re-attempt"}
            action = "reattempt"
            text += ": " + data.date + " / " + labels[data.slot]
        elif i == "address":
            payload = {"line1": data.line1.strip(), "landmark": data.landmark.strip(),
                       "pincode": data.pincode.strip(), "city": data.city.strip() or c["city"]}
            if not all(payload.values()) or not re.fullmatch(r"[0-9]{6}", payload["pincode"]):
                raise HTTPException(422, say(c["lang"], "bad_pin") if not re.fullmatch(r"[0-9]{6}", payload["pincode"]) else say(c["lang"], "ask_address"))
            action = "address"
            text += ": " + ", ".join(payload.values())
        else:
            action, payload = {
                "payment": ("payment-mode", {"mode": "prepaid"}),
                "return": ("rto", {"reason": "Customer confirmed refusal or disputed order"}),
                "human": ("human", {}), "confirm": ("confirm", {}), "change": ("decline", {}),
            }[i]
        result = handle(cid, text, guided=(action, payload))
        return {**result, "conversation": chat_snapshot(load(cid))}


@app.post("/api/chat/{cid}", dependencies=[Depends(customer_auth)])
def chat_send(cid: str, data: Text):
    with case_lock(load(cid)):
        result = handle(cid, data.text[:4000])
        return {**result, "conversation": chat_snapshot(load(cid))}


@app.get("/brand.css", include_in_schema=False)
def brand_styles():
    return Response(Path(__file__).with_name("brand.css").read_text(), media_type="text/css",
                    headers={"Cache-Control": "public, max-age=86400"})


@app.get("/brand-mark.png", include_in_schema=False)
def brand_mark():
    return Response(base64.b64decode(Path(__file__).with_name("brand-mark.b64").read_text()),
                    media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/", response_class=HTMLResponse)
def home():
    return HTMLResponse(Path(__file__).with_name("home.html").read_text(), headers={"Cache-Control": "no-store"})


@app.get("/login", response_class=HTMLResponse)
def login_ui():
    return HTMLResponse(Path(__file__).with_name("login.html").read_text(), headers={"Cache-Control": "no-store"})


@app.get("/ops", response_class=HTMLResponse)
def ops_ui():
    return HTMLResponse(Path(__file__).with_name("index.html").read_text(), headers={"Cache-Control": "no-store"})


@app.get("/chat/{cid}", response_class=HTMLResponse)
def chat_ui(cid: str):
    return HTMLResponse(Path(__file__).with_name("chat.html").read_text(), headers={"Cache-Control": "no-store"})
