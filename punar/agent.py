"""Deterministic multilingual policy engine; no customer data leaves for an LLM."""

import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo


def today():
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


def detect_language(text):
    """Conservative delivery-language signals; no external service or PII transfer."""
    tamil = bool(re.search(r"[\u0b80-\u0bff]", text))
    hindi = bool(re.search(r"[\u0900-\u097f]", text))
    if tamil and hindi:
        return None
    if tamil:
        return "ta"
    if hindi:
        return "hi"
    words = set(re.findall(r"[a-z]+", text.lower()))
    hinglish = {"haan", "nahi", "nahin", "kal", "parso", "aaj", "bhaiya",
               "ghar", "galat", "karo", "bhej", "bhejo", "chahiye", "sahi",
               "pagal", "bekaar", "paas", "lunga", "tha", "kaun", "kya",
               "mujhe", "shaam", "subah", "dopahar", "maaf", "theek"}
    if words & hinglish:
        return "hinglish"
    # Romanized Tamil only when delivery-specific signals are clear.
    if words & {"naalai", "maalai", "kaalai", "vendam", "venum", "anupunga"}:
        return "ta"
    english = {"deliver", "delivery", "tomorrow", "today", "morning", "evening",
               "afternoon", "parcel", "address", "return", "please", "payment",
               "cancel", "reschedule", "support", "ordered", "receive", "want"}
    if len(words & english) >= 2:
        return "en"
    return None


def language(text, prior="en"):
    return detect_language(text) or prior


def has(t, words):
    return any(w in t for w in words.split("|"))


def affirmative(t):
    return bool(
        re.fullmatch(
            r"(yes|yes[ ,]+(correct|please|confirm|do it)|ok(?:ay)?|confirm(?:ed)?|sure|haan(?:[ ,]+(?:sahi hai|kar do|please|confirm))?|ha(?:n)?|theek hai|हाँ(?:[, ]+सही है)?|हां|जी हाँ|ஆம்(?:[, ]+சரி)?|சரி)[.!। ]*",
            t.strip(),
            re.I,
        )
    )


MONTHS = {name: i for i, name in enumerate(
    ("january", "february", "march", "april", "may", "june", "july",
     "august", "september", "october", "november", "december"), 1)}
MONTHS.update({name[:3]: i for name, i in MONTHS.copy().items()})
MONTHS["sept"] = 9


def explicit_date(text):
    """Indian day-first dates, ISO dates and English month names. Invalid is not absent."""
    iso = re.search(r"(?<!\d)(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?!\d)", text)
    numeric = re.search(r"(?<![\d/-])(\d{1,2})[/.\-](\d{1,2})(?:[/.\-](\d{4}|\d{2}))?(?!\d|[/.\-]\d)", text)
    named = re.search(r"(?<!\w)(\d{1,2})(?:st|nd|rd|th)?\s+(" + "|".join(MONTHS) + r")(?:\s*,?\s*(\d{4}|\d{2}))?(?!\w)", text.lower())
    if not any((iso, numeric, named)):
        return False, None
    try:
        if iso:
            y, m, d = map(int, iso.groups())
        else:
            d, m, y = (numeric or named).groups()
            d = int(d)
            m = MONTHS[m] if named and not numeric else int(m)
            y = int(y) if y else today().year
            if y < 100:
                y += 2000
            # A year-less January date in late December can refer to next year.
            if not (numeric or named).group(3) and date(y, m, d) < today() and today().month == 12 and m == 1:
                y += 1
        return True, date(y, m, d).isoformat()
    except (ValueError, TypeError):
        return True, None


def extract(text, reason, pending=None, city=""):
    t = text.lower().strip()
    if re.fullmatch(
        r"stop[.! ]*|unsubscribe[.! ]*|opt out[.! ]*|stop bhejna band karo[.! ]*", t
    ):
        return "opt-out", {}
    if has(
        t,
        "idiot|useless|go to hell|worst company|pagal|bekaar|dimaag mat|बेकार|परेशान मत|பயனற்ற|தொல்லை",
    ):
        return "close", {}
    if has(t, "discount|refund|छूट|रिफंड|தள்ளுபடி"):
        return "no_promise", {}
    if has(t, "cricket|match|मैच|மேட்ச்|recommend a good phone|accha phone batao"):
        return "redirect", {}
    if affirmative(t) and pending:
        return "confirm", {}
    if re.fullmatch(
        r"(no|no thanks|not correct|nahi|nahin|गलत है|नहीं|இல்லை)[.!। ]*", t
    ):
        return "decline", {}
    if has(
        t,
        "human agent|talk to a person|speak to a human|customer support|insaan se|agent se baat|किसी इंसान से|மனிதரிடம்",
    ):
        return "human", {}
    if has(
        t,
        "do not cancel|don't cancel|don't return|do not return|cancel mat|wapas mat|रद्द मत|திருப்ப வேண்டாம்",
    ):
        return "ask_slot", {}
    if has(
        t,
        "never ordered|did not order|didn't order|cancel|return it|don't want|do not want|order hi nahi|order nahi|nahi chahiye|नहीं चाहिए|ऑर्डर नहीं|रद्द|वापस|ஆர்டர் செய்யவில்லை|ரத்து|வேண்டாம்|திருப்பி",
    ):
        return "rto", {"reason": "Customer confirmed refusal or disputed order"}
    if has(t, "pay online|online pay|upi|prepaid|ऑनलाइन|ஆன்லைனில்"):
        return "payment-mode", {"mode": "prepaid"}
    if (
        reason == "ADDRESS_ISSUE"
        or (pending or {}).get("action") == "address"
        or has(t, "address|pincode|पता|पिनकोड|முகவரி|பின்கோடு")
    ):
        prev = (
            (pending or {}).get("payload", {})
            if (pending or {}).get("action") == "address"
            else {}
        )
        pin = re.findall(r"(?<!\d)\d{5,7}(?!\d)", text)
        if (
            pin
            and prev
            and prev.get("line1")
            and not has(t, "flat|house|plot|address|sector|lane|முகவரி|पता")
        ):
            return "address", {**prev, "pincode": pin[-1]}
        if pin:
            body = re.split(
                r"(?:[,.।]\s*|\b)(?:pincode|pin code|pin|पिनकोड|பின்கோடு)\s*[: ]*",
                text,
                flags=re.I,
            )[0]
            body = re.sub(r"[, ]*" + re.escape(pin[-1]) + r".*$", "", body).strip(" ,.")
            body = re.sub(
                r"^.*?(?:full address:|it is |पता गलत है।|முகவரி தவறு\.|address galat hai\.|house no is missing\.|ghar ka number missing tha\.|the address is wrong\.)\s*",
                "",
                body,
                flags=re.I,
            )
            body = re.sub(r"^[, .]+", "", body)
            body = re.sub(r"^(?:it is |full address:\s*)", "", body, flags=re.I)
            parts = [p.strip() for p in body.split(",") if p.strip()]
            if parts:
                lm = re.sub(
                    r"^(?:near|landmark)\s+|\s+(?:ke paas|के पास|அருகில்)$",
                    "",
                    parts[-1],
                    flags=re.I,
                )
                line = ", ".join(parts[:-1]) if len(parts) > 1 else body
                return "address", {
                    "line1": line,
                    "landmark": lm if len(parts) > 1 else "",
                    "city": city,
                    "pincode": pin[-1],
                }
        # The first part of an address may arrive separately from its PIN.
        landmark = re.search(r"(?:landmark|near)\s*[: -]+(.+)", text, re.I)
        if landmark and prev:
            return "address", {
                **prev,
                "landmark": landmark.group(1).strip(" ,."),
                "pincode": prev.get("pincode", ""),
            }
        if re.search(r"\d", text) and has(t, "house|flat|plot|sector|lane|घर|வீடு"):
            line = re.sub(
                r"^(?:my address is|new address:|address:)\s*", "", text, flags=re.I
            )
            return "address", {
                **prev,
                "line1": line.strip(" ,."),
                "landmark": prev.get("landmark", ""),
                "city": city,
                "pincode": prev.get("pincode", ""),
            }
        return "ask_address", {}
    day = None
    if has(t, "day after tomorrow|parso|parson|परसों|மறுநாள்"):
        day = 2
    elif has(t, "tomorrow|कल|நாளை") or re.search(r"\bkal\b", t):
        day = 1
    elif has(t, "today|aaj|आज|இன்று"):
        day = 0
    slot = None
    if has(t, "morning|subah|सुबह|காலை"):
        slot = "morning"
    elif has(t, "afternoon|noon|dopahar|दोपहर|மதியம்"):
        slot = "afternoon"
    elif has(t, "evening|shaam|sham|शाम|மாலை"):
        slot = "evening"
    prev = (
        (pending or {}).get("payload", {})
        if (pending or {}).get("action") == "reattempt"
        else {}
    )
    date = (
        (today() + timedelta(days=day)).isoformat()
        if day is not None
        else prev.get("date")
    )
    explicit, parsed = explicit_date(t)
    if explicit:
        date = parsed
    slot = slot or prev.get("slot")
    if not (
        day is not None
        or explicit
        or has(
            t,
            "morning|subah|सुबह|காலை|afternoon|dopahar|दोपहर|மதியம்|evening|shaam|sham|शाम|மாலை",
        )
    ):
        return "ask_slot", {}
    if date or slot or explicit:
        return "reattempt", {
            "date": date,
            "slot": slot,
            "note": "Customer requested delivery re-attempt",
        }
    return "ask_slot", {}


COPY = {
    "en": {
        "start_slot": "We missed your delivery. Which day and slot (morning, afternoon, evening) works for you?",
        "start_address": "Your delivery address needs correction. Please share house number, full address, landmark and pincode.",
        "start_cod": "Was cash unavailable? Would you prefer online payment or another delivery slot?",
        "start_refused": "The courier reported a refusal. Do you still want the parcel, or should it be returned?",
        "ask_slot": "Please choose a date within the next 3 days (not Sunday) and morning, afternoon or evening.",
        "ask_address": "Please provide house number, full address, landmark and six-digit pincode.",
        "bad_pin": "That pincode is invalid or not serviceable. Please share a valid six-digit pincode.",
        "confirm": "Please confirm: {detail}. Reply YES to approve.",
        "done": "Your request has been updated successfully. Thank you.",
        "pending": "Your request is recorded but the carrier has not confirmed it yet. Operations will verify it.",
        "opt-out": "You have been opted out. We will not send further messages.",
        "close": "Sorry for the inconvenience. I will end this chat. You can contact delivery support for help.",
        "no_promise": "I cannot offer discounts or refunds. I can arrange another attempt or record a return if you prefer.",
        "redirect": "I can help with your parcel delivery only. How can I help with the delivery?",
        "reminder": "A quick reminder: please respond if you would like help with your delivery.",
    },
    "hinglish": {
        "start_slot": "Aapka parcel deliver nahi hua. Kaunsi date aur slot (subah, dopahar, shaam) sahi rahega?",
        "start_address": "Address mein problem hai. House number, poora address, landmark aur pincode bhejiye.",
        "start_cod": "Cash ready nahi tha? Online payment ya naya delivery slot chahiye?",
        "start_refused": "Courier ne refusal report kiya hai. Parcel chahiye ya wapas bhejna hai?",
        "ask_slot": "Aaj se 3 din tak ki date (Sunday nahi) aur subah, dopahar ya shaam batayein.",
        "ask_address": "House number, poora address, landmark aur 6 digit pincode bhejiye.",
        "bad_pin": "Yeh pincode valid/serviceable nahi hai. Sahi 6 digit pincode bhejiye.",
        "confirm": "Confirm kijiye: {detail}. Sahi hai toh haan boliye.",
        "done": "Aapki request successfully update ho gayi. Shukriya!",
        "pending": "Request record hai, carrier confirmation pending hai. Ops team verify karegi.",
        "opt-out": "Aap opt out ho gaye hain. Ab aur message nahi bhejenge.",
        "close": "Asuvidha ke liye maaf kijiye. Chat band kar rahe hain. Help ke liye delivery support se baat karein.",
        "no_promise": "Discount ya refund promise nahi kar sakte. Naya delivery attempt ya return mein help kar sakte hain.",
        "redirect": "Main sirf parcel delivery mein help kar sakta hoon. Delivery ke baare mein batayein.",
        "reminder": "Ek reminder: parcel delivery mein help chahiye toh reply karein.",
    },
    "hi": {
        "start_slot": "आपका पार्सल नहीं पहुँच पाया। कौन सा दिन और समय (सुबह, दोपहर, शाम) ठीक रहेगा?",
        "start_address": "कृपया घर का नंबर, पूरा पता, पहचान की जगह और पिनकोड भेजें।",
        "start_cod": "क्या आप ऑनलाइन भुगतान करना चाहेंगे या नई डिलीवरी का समय चुनेंगे?",
        "start_refused": "क्या आपको पार्सल चाहिए या वापस भेजना है?",
        "ask_slot": "आज से तीन दिन के भीतर रविवार छोड़कर दिन और सुबह, दोपहर या शाम चुनें।",
        "ask_address": "घर का नंबर, पूरा पता, पहचान की जगह और छह अंकों का पिनकोड भेजें।",
        "bad_pin": "यह पिनकोड मान्य नहीं है। सही छह अंकों का पिनकोड भेजें।",
        "confirm": "कृपया पुष्टि करें: {detail}। सही हो तो हाँ लिखें।",
        "done": "आपका अनुरोध सफलतापूर्वक अपडेट हो गया है। धन्यवाद।",
        "pending": "अनुरोध दर्ज है; पुष्टि बाकी है। हमारी टीम जाँच करेगी।",
        "opt-out": "अब आपको और संदेश नहीं भेजे जाएंगे।",
        "close": "असुविधा के लिए क्षमा करें। सहायता के लिए डिलीवरी टीम से संपर्क करें।",
        "no_promise": "छूट या रिफंड का वादा नहीं कर सकते। दोबारा डिलीवरी या वापसी में मदद कर सकते हैं।",
        "redirect": "मैं केवल आपके पार्सल की डिलीवरी में सहायता कर सकता हूँ।",
        "reminder": "यदि डिलीवरी में मदद चाहिए तो कृपया जवाब दें।",
    },
    "ta": {
        "start_slot": "உங்கள் பார்சல் வழங்கப்படவில்லை. எந்த நாள் மற்றும் நேரம் (காலை, மதியம், மாலை) வசதியானது?",
        "start_address": "வீட்டு எண், முழு முகவரி, அடையாள இடம் மற்றும் பின்கோடு அனுப்பவும்.",
        "start_cod": "ஆன்லைனில் பணம் செலுத்த விரும்புகிறீர்களா அல்லது வேறு நேரம் வேண்டுமா?",
        "start_refused": "பார்சல் வேண்டுமா அல்லது திருப்பி அனுப்பவா?",
        "ask_slot": "இன்றிலிருந்து மூன்று நாட்களுக்குள் ஞாயிறு தவிர நாள் மற்றும் நேரத்தை தெரிவிக்கவும்.",
        "ask_address": "வீட்டு எண், முகவரி, அடையாள இடம் மற்றும் ஆறு இலக்க பின்கோடு தேவை.",
        "bad_pin": "இந்த பின்கோடு செல்லாது. சரியான ஆறு இலக்க பின்கோடு அனுப்பவும்.",
        "confirm": "உறுதிப்படுத்தவும்: {detail}. சரி என்றால் ஆம் என்று பதிலளிக்கவும்.",
        "done": "உங்கள் கோரிக்கை வெற்றிகரமாக புதுப்பிக்கப்பட்டது. நன்றி.",
        "pending": "கோரிக்கை பதிவு செய்யப்பட்டுள்ளது; உறுதிப்படுத்தல் நிலுவையில் உள்ளது.",
        "opt-out": "இனி உங்களுக்கு செய்தி அனுப்ப மாட்டோம்.",
        "close": "சிரமத்திற்கு மன்னிக்கவும். உதவிக்கு விநியோக குழுவை தொடர்பு கொள்ளவும்.",
        "no_promise": "தள்ளுபடி அல்லது பணத்தைத் திருப்பித் தருவதாக உறுதி அளிக்க முடியாது.",
        "redirect": "பார்சல் விநியோகத்திற்கு மட்டுமே உதவ முடியும்.",
        "reminder": "விநியோக உதவி தேவைப்பட்டால் பதிலளிக்கவும்.",
    },
}


def say(lang, key, **kwargs):
    return COPY.get(lang, COPY["en"])[key].format(**kwargs)


def opening(reason, lang):
    return say(
        lang,
        {
            "ADDRESS_ISSUE": "start_address",
            "COD_NOT_READY": "start_cod",
            "CUSTOMER_REFUSED": "start_refused",
            "NOT_ORDERED": "start_refused",
            "CUSTOMER_NOT_ORDERED": "start_refused",
        }.get(reason, "start_slot"),
    )
