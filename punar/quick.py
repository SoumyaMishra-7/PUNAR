"""Customer-facing structured choices; no carrier mutation happens here."""
from datetime import timedelta
from .policy import brand_policy

LABELS = {
    "en": {
        "schedule": "Reschedule delivery", "address": "Correct address / landmark",
        "payment": "Pay online", "return": "Return parcel", "human": "Talk to support",
        "confirm": "Yes, confirm", "change": "No, change", "date": "Select date",
        "slot": "Delivery slot", "morning": "Morning", "afternoon": "Afternoon",
        "evening": "Evening", "propose": "Review request", "line1": "House number and address",
        "landmark": "Nearby landmark", "pincode": "Six-digit pincode", "city": "City",
        "message": "Type a message…", "send": "Send", "stop": "Stop messages",
        "waiting": "Your message will be reviewed by our operations team.",
        "processing": "Carrier confirmation is pending. Please wait for an update.",
        "invalid": "Please select an available date and slot.", "retry": "Could not complete the request. Please retry or contact support.",
        "back": "Back", "choose": "Choose an option or type a message",
    },
    "hinglish": {
        "schedule": "Nayi delivery date", "address": "Address / landmark sahi karein",
        "payment": "Online payment", "return": "Parcel wapas", "human": "Support se baat",
        "confirm": "Haan, confirm", "change": "Nahi, badlein", "date": "Date chunein",
        "slot": "Delivery ka time", "morning": "Subah", "afternoon": "Dopahar",
        "evening": "Shaam", "propose": "Request check karein", "line1": "House number aur address",
        "landmark": "Paas ka landmark", "pincode": "6 digit pincode", "city": "Shehar",
        "message": "Message likhiye…", "send": "Bhejein", "stop": "Messages band karein",
        "waiting": "Ops team aapka message dekhegi.", "processing": "Carrier ki confirmation pending hai. Update ka wait karein.",
        "invalid": "Available date aur time chunein.", "retry": "Request complete nahi hui. Dobara try karein ya support se baat karein.",
        "back": "Wapas", "choose": "Option chunein ya message likhein",
    },
    "hi": {
        "schedule": "डिलीवरी का नया समय", "address": "पता / पहचान की जगह सुधारें",
        "payment": "ऑनलाइन भुगतान", "return": "पार्सल वापस भेजें", "human": "सहायता से बात करें",
        "confirm": "हाँ, पुष्टि करें", "change": "नहीं, बदलें", "date": "दिन चुनें",
        "slot": "डिलीवरी का समय", "morning": "सुबह", "afternoon": "दोपहर",
        "evening": "शाम", "propose": "अनुरोध देखें", "line1": "घर का नंबर और पता",
        "landmark": "पास की पहचान की जगह", "pincode": "छह अंकों का पिनकोड", "city": "शहर",
        "message": "संदेश लिखें…", "send": "भेजें", "stop": "संदेश बंद करें",
        "waiting": "हमारी टीम आपका संदेश देखेगी।", "processing": "कैरियर की पुष्टि बाकी है। अपडेट की प्रतीक्षा करें।",
        "invalid": "उपलब्ध दिन और समय चुनें।", "retry": "अनुरोध पूरा नहीं हुआ। फिर प्रयास करें या सहायता लें।",
        "back": "वापस", "choose": "विकल्प चुनें या संदेश लिखें",
    },
    "ta": {
        "schedule": "விநியோக நேரத்தை மாற்று", "address": "முகவரி / அடையாள இடத்தை திருத்து",
        "payment": "ஆன்லைன் கட்டணம்", "return": "பார்சலை திருப்பி அனுப்பு", "human": "உதவிக் குழுவிடம் பேசு",
        "confirm": "ஆம், உறுதி செய்", "change": "இல்லை, மாற்று", "date": "தேதியைத் தேர்வு செய்",
        "slot": "விநியோக நேரம்", "morning": "காலை", "afternoon": "மதியம்",
        "evening": "மாலை", "propose": "கோரிக்கையைச் சரிபார்", "line1": "வீட்டு எண் மற்றும் முகவரி",
        "landmark": "அருகிலுள்ள அடையாள இடம்", "pincode": "ஆறு இலக்க அஞ்சல் குறியீடு", "city": "நகரம்",
        "message": "செய்தியை எழுதுங்கள்…", "send": "அனுப்பு", "stop": "செய்திகளை நிறுத்து",
        "waiting": "எங்கள் குழு உங்கள் செய்தியைப் பார்க்கும்.", "processing": "விநியோக நிறுவனத்தின் உறுதிப்படுத்தல் நிலுவையில் உள்ளது.",
        "invalid": "கிடைக்கும் தேதி மற்றும் நேரத்தை தேர்ந்தெடுக்கவும்.", "retry": "கோரிக்கை நிறைவேறவில்லை. மீண்டும் முயலவும் அல்லது உதவி பெறவும்.",
        "back": "பின்செல்", "choose": "விருப்பத்தைத் தேர்ந்தெடுக்கவும் அல்லது செய்தி எழுதவும்",
    },
}
LANGUAGE_NAMES = {"en": "English", "hi": "हिन्दी", "hinglish": "Hinglish", "ta": "தமிழ்"}
STATUS_LABELS = {
    "en": {"HUMAN": "Human support", "CONTACTED": "Awaiting reply", "AWAITING_CONFIRMATION": "Awaiting confirmation", "PENDING_WRITE": "Carrier pending", "RESOLVED": "Resolved", "CLOSED": "Closed", "OPTED_OUT": "Opted out"},
    "hinglish": {"HUMAN": "Support team", "CONTACTED": "Reply ka wait", "AWAITING_CONFIRMATION": "Confirmation ka wait", "PENDING_WRITE": "Carrier pending", "RESOLVED": "Ho gaya", "CLOSED": "Band", "OPTED_OUT": "Messages band"},
    "hi": {"HUMAN": "मानव सहायता", "CONTACTED": "उत्तर की प्रतीक्षा", "AWAITING_CONFIRMATION": "पुष्टि की प्रतीक्षा", "PENDING_WRITE": "कैरियर की पुष्टि बाकी", "RESOLVED": "पूरा हुआ", "CLOSED": "बंद", "OPTED_OUT": "संदेश बंद"},
    "ta": {"HUMAN": "மனித உதவி", "CONTACTED": "பதிலுக்காக காத்திருக்கிறது", "AWAITING_CONFIRMATION": "உறுதிக்காக காத்திருக்கிறது", "PENDING_WRITE": "நிறுவன உறுதி நிலுவை", "RESOLVED": "நிறைவடைந்தது", "CLOSED": "முடிந்தது", "OPTED_OUT": "செய்திகள் நிறுத்தப்பட்டன"},
}
LANGUAGE_HINT = {
    "en": "Not sure which language you prefer? Choose above.",
    "hinglish": "Apni pasand ki language upar chunein.",
    "hi": "कृपया ऊपर अपनी पसंद की भाषा चुनें।",
    "ta": "மேலே உங்கள் விருப்ப மொழியைத் தேர்வு செய்யுங்கள்.",
}
ACTION = {"schedule": "reattempt", "address": "address", "payment": "payment-mode", "return": "rto"}
SLOTS = ("morning", "afternoon", "evening")
REASON_ORDER = {
    "ADDRESS_ISSUE": ("address", "schedule", "return"),
    "COD_NOT_READY": ("payment", "schedule", "return"),
    "CUSTOMER_REFUSED": ("return", "schedule", "address"),
    "NOT_ORDERED": ("human", "return"),
    "CUSTOMER_NOT_ORDERED": ("human", "return"),
}


def choices(c, day):
    labels = LABELS.get(c["lang"], LABELS["en"])
    status = c["status"]
    pending = c.get("pending") or {}
    allowed = brand_policy(c["brand"])["allowed_actions"]
    if status == "AWAITING_CONFIRMATION" and pending.get("validated"):
        ids = ["confirm", "change"] if pending["action"] in allowed else ["change"]
    elif status in ("CONTACTED", "AWAITING_CONFIRMATION"):
        order = REASON_ORDER.get(c["reason"], ("schedule", "address", "return"))
        ids = list(dict.fromkeys([i for i in (*order, "human") if i == "human" or ACTION[i] in allowed]))
    else:
        ids = []
    dates = [(day + timedelta(days=i)).isoformat() for i in range(4) if (day + timedelta(days=i)).weekday() != 6]
    draft = pending.get("payload", {}) if pending.get("action") == "reattempt" else {}
    return {
        "language": c["lang"], "labels": labels,
        "language_options": [{"id": k, "label": v} for k, v in LANGUAGE_NAMES.items() if k in brand_policy(c["brand"])["languages"]],
        "language_source": c.get("language_source", "auto"),
        "language_uncertain": c.get("language_uncertain", False),
        "language_hint": LANGUAGE_HINT[c["lang"]],
        "status_label": STATUS_LABELS[c["lang"]].get(status, status),
        "buttons": [{"id": i, "label": labels[i]} for i in ids],
        "dates": dates, "slots": [{"id": s, "label": labels[s]} for s in SLOTS],
        "draft": {"date": draft.get("date"), "slot": draft.get("slot")},
        "city": c.get("city", "") if "address" in ids else "",
        "revision": f'{len(c["messages"])}:{status}:{c["updated"]}',
    }
