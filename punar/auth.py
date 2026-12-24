"""Server-only Firebase identity exchange, opaque sessions, and workspace roles."""
import base64
import json
import hashlib
import logging
import hmac
import os
import secrets
import time
import threading
from collections import defaultdict, deque
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException, Request, Response

# HTTPX INFO request URLs can include the Firebase key query parameter.
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger("punar.auth")

COOKIE = "__Host-punar_session"
SESSION_SECONDS = 8 * 3600
DEMO_SECONDS = 3600
_lock = threading.Lock()
_buckets = defaultdict(deque)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def firebase_configured():
    return bool(os.getenv("FIREBASE_WEB_API_KEY") and os.getenv("FIREBASE_PROJECT_ID"))


def firebase_error(response, action):
    """Translate only known provider codes; never log or return raw provider payloads."""
    try:
        error = response.json().get("error", {})
        raw = str(error.get("message", ""))
        reasons = {d.get("reason") for d in error.get("details", []) if isinstance(d, dict)}
    except (ValueError, TypeError, AttributeError):
        raw, reasons = "", set()
    code = raw.split(" : ", 1)[0]
    if "API_KEY_INVALID" in reasons or code == "API_KEY_INVALID" or raw.startswith("API key not valid"):
        status, message, safe = 503, "Firebase API key is invalid. Check FIREBASE_WEB_API_KEY in Render.", "API_KEY_INVALID"
    elif reasons & {"API_KEY_SERVICE_BLOCKED", "API_KEY_HTTP_REFERRER_BLOCKED", "API_KEY_IP_ADDRESS_BLOCKED", "SERVICE_DISABLED"}:
        status, message, safe = 503, "Firebase key or Identity Toolkit API access is restricted. Check Google Cloud API key restrictions.", "KEY_RESTRICTED"
    else:
        mapping = {
            "EMAIL_EXISTS": (409, "Account already exists; sign in instead."),
            "INVALID_EMAIL": (422, "Enter a valid email address."),
            "WEAK_PASSWORD": (422, "Password does not meet the Firebase password policy."),
            "PASSWORD_DOES_NOT_MEET_REQUIREMENTS": (422, "Choose a stronger password matching the Firebase password policy."),
            "OPERATION_NOT_ALLOWED": (503, "Email/password authentication is not enabled in Firebase. Enable the Email/Password provider."),
            "CONFIGURATION_NOT_FOUND": (503, "Firebase Authentication is not initialized for this project. Open Authentication and enable Email/Password."),
            "PROJECT_NOT_FOUND": (503, "Firebase project configuration could not be found. Check the project ID and Web API key."),
            "INVALID_LOGIN_CREDENTIALS": (401, "Email or password is incorrect. Register first if you do not have an account."),
            "INVALID_PASSWORD": (401, "Email or password is incorrect."),
            "EMAIL_NOT_FOUND": (401, "Email or password is incorrect."),
            "USER_DISABLED": (403, "This account is disabled. Contact your administrator."),
            "TOO_MANY_ATTEMPTS_TRY_LATER": (429, "Too many attempts. Try again later."),
            "QUOTA_EXCEEDED": (429, "Firebase request quota reached. Try again later."),
            "INVALID_ID_TOKEN": (401, "Firebase session could not be verified. Please sign in again."),
            "MISSING_RECAPTCHA_TOKEN": (503, "Firebase requires an additional CAPTCHA configuration. Contact your administrator."),
        }
        status, message = mapping.get(code, (503 if response.status_code >= 500 else 401, "Authentication request unsuccessful. Contact your administrator."))
        safe = code if code in mapping else "UNMAPPED"
    logger.warning("firebase_request_failed action=%s category=%s status=%s", action, safe, response.status_code)
    return HTTPException(status, message)


def firebase_call(action, payload):
    """Google HTTPS exchanges only; no provider key or raw error returned."""
    key = os.getenv("FIREBASE_WEB_API_KEY", "").strip()
    if not firebase_configured():
        raise HTTPException(503, "Account sign-in is not configured yet. Try the isolated demo.")
    try:
        response = httpx.post(
            "https://identitytoolkit.googleapis.com/v1/accounts:" + action,
            params={"key": key}, json=payload, timeout=12,
        )
        if response.status_code != 200:
            raise firebase_error(response, action)
        return response.json()
    except HTTPException:
        raise
    except (httpx.HTTPError, ValueError):
        logger.warning("firebase_transport_failed action=%s", action)
        raise HTTPException(503, "Authentication provider unavailable.") from None

def register(email, password):
    result = firebase_call("signUp", {"email": email, "password": password, "returnSecureToken": True})
    try:
        firebase_call("sendOobCode", {"requestType": "VERIFY_EMAIL", "idToken": result["idToken"]})
    except HTTPException as exc:
        raise HTTPException(exc.status_code, "Account created, but verification email could not be sent. Sign in and request verification again. " + exc.detail) from None


def login(email, password):
    result = firebase_call("signInWithPassword", {"email": email, "password": password, "returnSecureToken": True})
    # Lookup over Google's authenticated HTTPS API validates the provider-issued ID token.
    token = result["idToken"]
    users = firebase_call("lookup", {"idToken": token}).get("users", [])
    try:
        encoded = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
        if claims["aud"] != os.environ["FIREBASE_PROJECT_ID"] or claims["iss"] != "https://securetoken.google.com/" + os.environ["FIREBASE_PROJECT_ID"]:
            raise ValueError("wrong project")
    except (ValueError, KeyError, IndexError):
        raise HTTPException(401, "Authentication project mismatch.") from None
    if len(users) != 1 or not users[0].get("localId"):
        raise HTTPException(401, "Authentication unsuccessful.")
    u = users[0]
    if not u.get("emailVerified"):
        try:
            firebase_call("sendOobCode", {"requestType": "VERIFY_EMAIL", "idToken": token})
        except HTTPException as exc:
            raise HTTPException(exc.status_code, "Email verification required. Could not resend: " + exc.detail) from None
        raise HTTPException(403, "Email verification required. A verification email has been requested; check your inbox or spam, then sign in.")
    return {"uid": u["localId"], "email": u["email"].casefold()}


def rate(request, name, limit, seconds=60):
    """Per-instance coarse abuse protection; bounded memory and no forwarded-IP trust."""
    now = time.monotonic()
    k = (name, request.client.host if request.client else "unknown")
    with _lock:
        if len(_buckets) >= 4096 and k not in _buckets:
            for old in list(_buckets):
                if not _buckets[old] or now - _buckets[old][-1] > 3600:
                    del _buckets[old]
            if len(_buckets) >= 4096:
                raise HTTPException(429, "Try again later.")
        q = _buckets[k]
        while q and now-q[0] >= seconds:
            q.popleft()
        if len(q) >= limit:
            raise HTTPException(429, "Too many requests. Try again later.")
        q.append(now)


def same_origin(request):
    # JSON-only writes and SameSite=Strict cookie; reject foreign Origin/Sec-Fetch-Site.
    origin = request.headers.get("origin")
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(403, "Cross-site request rejected.")
    if origin and urlsplit(origin).netloc != request.headers.get("host"):
        raise HTTPException(403, "Cross-site request rejected.")


def init(con):
    con.execute("CREATE TABLE IF NOT EXISTS workspace_members (uid TEXT PRIMARY KEY, email TEXT NOT NULL, workspace TEXT NOT NULL, role TEXT NOT NULL)")
    con.execute("CREATE TABLE IF NOT EXISTS web_sessions (token_hash TEXT PRIMARY KEY, uid TEXT NOT NULL, workspace TEXT NOT NULL, role TEXT NOT NULL, expires BIGINT NOT NULL)")
    con.execute("CREATE TABLE IF NOT EXISTS workspace_invites (token_hash TEXT PRIMARY KEY, workspace TEXT NOT NULL, email TEXT NOT NULL, expires BIGINT NOT NULL)")
    con.execute("CREATE TABLE IF NOT EXISTS eval_grants (cid TEXT PRIMARY KEY)")


def issue(db, response, uid, workspace, role, seconds):
    token = secrets.token_urlsafe(32)
    with db() as con:
        con.execute("DELETE FROM web_sessions WHERE expires <= ?", (int(time.time()),))
        con.execute("INSERT INTO web_sessions VALUES (?,?,?,?,?)", (digest(token), uid, workspace, role, int(time.time()) + seconds))
    response.set_cookie(COOKIE, token, max_age=seconds, secure=True, httponly=True, samesite="strict", path="/")


def revoke(db, request, response):
    token = request.cookies.get(COOKIE)
    if token:
        with db() as con:
            con.execute("DELETE FROM web_sessions WHERE token_hash=?", (digest(token),))
    response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="strict", path="/")


def session(db, request):
    token = request.cookies.get(COOKIE)
    if not token or len(token) > 100:
        raise HTTPException(401, "Sign in or open the demo.")
    with db() as con:
        row = con.execute("SELECT uid,workspace,role,expires FROM web_sessions WHERE token_hash=?", (digest(token),)).fetchone()
        if not row or row[3] <= time.time():
            raise HTTPException(401, "Session expired.")
        uid, workspace, role, _ = row
        if role != "guest":
            member = con.execute("SELECT workspace,role,email FROM workspace_members WHERE uid=?", (uid,)).fetchone()
            if not member or tuple(member[:2]) != (workspace, role):
                raise HTTPException(401, "Workspace access changed; sign in again.")
            if workspace == "pilot" and role == "admin" and member[2] != os.getenv("PUNAR_OWNER_EMAIL", "").strip().casefold():
                raise HTTPException(401, "Pilot owner access changed.")
    return {"uid": uid, "workspace": workspace, "role": role}


def member(db, identity, invite=""):
    uid, email = identity["uid"], identity["email"]
    owner = os.getenv("PUNAR_OWNER_EMAIL", "").strip().casefold()
    with db() as con:
        row = con.execute("SELECT workspace,role FROM workspace_members WHERE uid=?", (uid,)).fetchone()
        if row and not (owner and email == owner):
            if row[0] == "pilot" and row[1] == "admin":
                raise HTTPException(403, "Pilot owner access changed.")
            if not invite:
                return row[0], row[1]
            if row[0] == "pilot":
                raise HTTPException(409, "Pilot members cannot switch workspace by invite.")
        if owner and hmac.compare_digest(email, owner):
            workspace, role = "pilot", "admin"
        elif invite:
            item = con.execute("SELECT workspace,email,expires FROM workspace_invites WHERE token_hash=?", (digest(invite),)).fetchone()
            if not item or item[1] != email or item[2] < time.time():
                raise HTTPException(403, "Invitation invalid or expired.")
            result = con.execute("DELETE FROM workspace_invites WHERE token_hash=?", (digest(invite),))
            if result.rowcount != 1:
                raise HTTPException(409, "Invitation already used.")
            workspace, role = item[0], "operator"
        else:
            workspace, role = "org-" + secrets.token_hex(16), "admin"
        con.execute("INSERT INTO workspace_members VALUES (?,?,?,?) ON CONFLICT(uid) DO UPDATE SET email=excluded.email,workspace=excluded.workspace,role=excluded.role", (uid, email, workspace, role))
    return workspace, role
