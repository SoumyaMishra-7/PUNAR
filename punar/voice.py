"""Optional, opt-in Twilio voice fallback for a verified pilot test recipient.

Never dials NDR dataset phone numbers. Only an explicitly consented sandbox case
can use the operator-configured verified test destination. No call recording.
"""

import os
import re
from xml.sax.saxutils import escape

import httpx

PROMPTS = {
    "en": (
        "en-IN",
        "Hello. This is Punar delivery support. We could not reach you in chat. Please open your delivery chat to choose a new delivery option. Thank you.",
    ),
    "hinglish": (
        "hi-IN",
        "नमस्ते। यह पुनर डिलीवरी सहायता है। कृपया अपनी डिलीवरी चैट में जवाब दें। धन्यवाद।",
    ),
    "hi": (
        "hi-IN",
        "नमस्ते। यह पुनर डिलीवरी सहायता है। कृपया अपनी डिलीवरी चैट खोलकर जवाब दें। धन्यवाद।",
    ),
    # Default English voice is a safe fallback where Tamil is not configured.
    "ta": (
        "en-IN",
        "Hello. This is Punar delivery support. Please reply in your delivery chat. Thank you.",
    ),
}


def configuration():
    if os.getenv("VOICE_ENABLED", "").lower() not in ("1", "true", "yes"):
        return None
    sid = os.getenv("TWILIO_ACCOUNT_SID", "")
    auth = os.getenv("TWILIO_AUTH_TOKEN", "")
    source = os.getenv("TWILIO_FROM", "")
    target = os.getenv("VOICE_TEST_TO", "")
    if not (
        re.fullmatch(r"AC[0-9a-fA-F]{32}", sid)
        and auth
        and re.fullmatch(r"\+[1-9]\d{7,14}", source)
        and re.fullmatch(r"\+[1-9]\d{7,14}", target)
    ):
        return None
    return sid, auth, source, target


def enabled():
    return configuration() is not None


def place_test_call(language):
    cfg = configuration()
    if not cfg:
        return "disabled"
    sid, auth, source, target = cfg
    locale, script = PROMPTS.get(language, PROMPTS["en"])
    twiml = (
        f'<Response><Say language="{locale}">{escape(script)}</Say><Hangup/></Response>'
    )
    try:
        response = httpx.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls.json",
            auth=(sid, auth),
            data={
                "From": source,
                "To": target,
                "Twiml": twiml,
                "Timeout": "20",
                "Record": "false",
            },
            timeout=10,
        )
        return "queued" if response.status_code in (200, 201) else "rejected"
    except httpx.HTTPError:
        # A lost response may mean the call was queued. Never blindly redial.
        return "unverified"
