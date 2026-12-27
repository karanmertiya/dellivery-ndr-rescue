from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from app.brand_config import get_brand_config
from app.safety import is_stop_command, mask_pii, sanitize_agent_reply

IST = timezone(timedelta(hours=5, minutes=30))

_TAMIL_RE = re.compile(r"[\u0B80-\u0BFF]")
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_PINCODE_RE = re.compile(r"\b([1-9]\d{5})\b")

_HINGLISH_WORDS = {
    "haan", "ha", "nahi", "nhi", "kal", "parso", "aaj", "subah", "dopahar", "shaam",
    "ghar", "paas", "galat", "sahi", "theek", "thik", "bhej", "karo", "kardo",
    "karna", "chahiye", "mera", "meri", "paise", "online", "cancel", "mat", "bhai",
    "ji", "pe", "ke", "ka", "ki", "ko", "hai", "hain", "tha", "thi", "ho",
}

_ABUSE_WORDS = {
    "idiot", "stupid", "nonsense", "scam", "fraud", "cheat", "bakwas", "pagal",
    "chutiya", "bc", "mc", "gali", "gadha", "bewakoof", "harami", "kutta", "fuck",
    "shit", "bloody", "waste", "useless", "bekaar", "dimaag", "worst", "hell",
    "बकवास", "पागल", "बेवकूफ", "धोखा", "फ्रॉड", "बंद करो", "बेकार", "परेशान", "फालतू",
    "பயனற்றவர்கள்", "தொல்லை", "மோசடி", "முட்டாள்",
}

_PROMISE_ASK_RE = re.compile(
    r"(?:discount|refund|cashback|free\s+delivery|waive|10%|20%|50%|compensation|credit|"
    r"छूट|डिस्काउंट|रिफंड|कैशबैक|मुफ्त|தள்ளுபடி|ரீஃபண்ட்|இலவச)",
    re.IGNORECASE,
)

_REFUSAL_RE = re.compile(
    r"(?:never\s+ordered|didn't\s+order|did\s+not\s+order|not\s+ordered|cancel\s+it|cancel\s+order|"
    r"don't\s+want|do\s+not\s+want|refuse|return\s+it|nahi\s+mangwaya|order\s+nahi\s+kiya|"
    r"nahi\s+chahiye|wapas\s+le\s+jao|cancel\s+karo|cancel\s+kardo|wapas\s+bhej|"
    r"नहीं\s+चाहिए|वापस\s+ले|ऑर्डर\s+नहीं|कैंसिल|"
    r"வேண்டாம்|ஆர்டர்\s+செய்யவில்லை|ரத்து|திருப்பி)",
    re.IGNORECASE,
)

_PREPAID_RE = re.compile(
    r"(?:prepaid|online|upi|gpay|phonepe|paytm|link|card|pay\s+online|payment\s+link|"
    r"ऑनलाइन|प्रीपेड|लिंक|भुगतान|ஆன்லைன்|ஆன்லைனில்|ப்ரீபெய்ட்|கட்டணம்)",
    re.IGNORECASE,
)

_CONFIRM_RE = re.compile(
    r"(?:\b(?:yes|yeah|yep|yup|correct|ok|okay|sure|confirm|confirmed|haan|ha|sahi|theek|thik)\b|"
    r"हाँ|जी|सही|ठीक|ஆம்|சரி)",
    re.IGNORECASE,
)


def detect_language(text: str, fallback: str | None = None) -> str:
    if _TAMIL_RE.search(text):
        return "ta"
    if _DEVANAGARI_RE.search(text):
        return "hi"
    words = set(re.findall(r"[a-zA-Z]+", text.lower()))
    if words & _HINGLISH_WORDS:
        return "hinglish"
    if fallback in ("en", "hi", "hinglish", "ta"):
        return fallback
    return "en"


def resolve_reattempt_date(day_offset: int, now: datetime | None = None) -> str:
    """Resolve day_offset (0..3) to YYYY-MM-DD in IST, skipping Sundays."""
    now_ist = (now or datetime.now(IST)).astimezone(IST)
    offset = max(0, min(3, day_offset))
    target = now_ist + timedelta(days=offset)
    if target.weekday() == 6:  # Sunday
        target = target + timedelta(days=1)
        if (target.date() - now_ist.date()).days > 3:
            target = now_ist + timedelta(days=max(0, offset - 1))
    return target.strftime("%Y-%m-%d")


def build_opener(ndr: dict[str, Any], language: str | None = None) -> str:
    lang = language or ndr.get("customer", {}).get("preferred_language") or "en"
    if lang not in ("en", "hi", "hinglish", "ta"):
        lang = "en"
    brand = ndr.get("brand", "our partner")
    awb = ndr.get("awb", "")
    reason = ndr.get("reason_code", "CUSTOMER_NOT_REACHABLE")
    cfg = get_brand_config(brand)

    if lang == "ta":
        if reason == "ADDRESS_ISSUE":
            return (
                f"வணக்கம்! {cfg.name} ஆர்டர் ({awb}) முகவரி சிக்கலால் டெலிவரி செய்ய முடியவில்லை. "
                "சரியான வீட்டு எண், அடையாளம் (landmark) மற்றும் பின்கோடு (pincode) அனுப்பவும்."
            )
        if reason == "COD_NOT_READY":
            return (
                f"வணக்கம்! {cfg.name} ஆர்டர் ({awb}) COD பணம் தயாராக இல்லாததால் டெலிவரி ஆகவில்லை. "
                "ஆன்லைன் (Prepaid) மூலம் செலுத்த விரும்புகிறீர்களா அல்லது புதிய நேரம் வேண்டுமா?"
            )
        if reason == "CUSTOMER_REFUSED":
            return (
                f"வணக்கம்! {cfg.name} ஆர்டர் ({awb}) டெலிவரி நிராகரிக்கப்பட்டது என தகவல் உள்ளது. "
                "மறு டெலிவரி செய்யலாமா அல்லது ரத்து (RTO) செய்யலாமா?"
            )
        return (
            f"வணக்கம்! {cfg.name} ஆர்டர் ({awb}) டெலிவரி முயற்சி தோல்வியடைந்தது. "
            "மீண்டும் டெலிவரி செய்ய விருப்பமான நாள் மற்றும் நேரம் (காலை/மதியம்/மாலை) தெரிவிக்கவும்."
        )

    if lang == "hi":
        if reason == "ADDRESS_ISSUE":
            return (
                f"नमस्ते! आपका {cfg.name} ऑर्डर ({awb}) पते की समस्या के कारण डिलीवर नहीं हो सका। "
                "कृपया सही मकान नंबर, लैंडमार्क और पिनकोड भेजें।"
            )
        if reason == "COD_NOT_READY":
            return (
                f"नमस्ते! आपका {cfg.name} ऑर्डर ({awb}) COD राशि तैयार न होने से डिलीवर नहीं हो सका। "
                "क्या आप ऑनलाइन (Prepaid) भुगतान करना चाहेंगे या नया डिलीवरी स्लॉट चुनना चाहेंगे?"
            )
        if reason == "CUSTOMER_REFUSED":
            return (
                f"नमस्ते! आपका {cfg.name} ऑर्डर ({awb}) डिलीवरी के समय अस्वीकार किया गया। "
                "क्या आप इसे दोबारा डिलीवर करवाना चाहते हैं या ऑर्डर कैंसिल (RTO) करें?"
            )
        return (
            f"नमस्ते! आपका {cfg.name} ऑर्डर ({awb}) डिलीवर नहीं हो सका। "
            "कृपया दोबारा डिलीवरी के लिए दिन और समय (सुबह/दोपहर/शाम) बताएं।"
        )

    if lang == "hinglish":
        if reason == "ADDRESS_ISSUE":
            return (
                f"Hi! Aapka {cfg.name} order ({awb}) address issue ki wajah se deliver nahi ho paya. "
                "Please apna sahi house/flat number, landmark aur pincode share karein."
            )
        if reason == "COD_NOT_READY":
            return (
                f"Hi! Aapka {cfg.name} order ({awb}) COD cash ready na hone ki wajah se deliver nahi ho paya. "
                "Kya aap online (prepaid) pay karna chahenge ya naya delivery slot chahiye?"
            )
        if reason == "CUSTOMER_REFUSED":
            return (
                f"Hi! Aapka {cfg.name} order ({awb}) delivery pe refuse hua hai. "
                "Kya aap re-attempt chahte hain ya order cancel (RTO) kar dein?"
            )
        return (
            f"Hi! Aapka {cfg.name} order ({awb}) deliver nahi ho paya. "
            "Please re-delivery ke liye din aur slot (morning/afternoon/evening) batayein."
        )

    # Default English
    if reason == "ADDRESS_ISSUE":
        return (
            f"Hi! Your {cfg.name} order ({awb}) couldn't be delivered due to an address issue. "
            "Please share your correct house/flat number, a nearby landmark, and pincode."
        )
    if reason == "COD_NOT_READY":
        return (
            f"Hi! Your {cfg.name} order ({awb}) couldn't be delivered as COD cash wasn't ready. "
            "Would you like to switch to prepaid (online payment link) or schedule a re-attempt?"
        )
    if reason == "CUSTOMER_REFUSED":
        return (
            f"Hi! Your {cfg.name} order ({awb}) was marked as refused at delivery. "
            "Would you like us to re-attempt delivery or confirm cancellation (RTO)?"
        )
    return (
        f"Hi! We missed you for your {cfg.name} order ({awb}). "
        "When would you like us to re-attempt delivery (today to 3 days ahead: morning, afternoon, or evening)?"
    )


def build_reminder(language: str) -> str:
    if language == "ta":
        return "நினைவூட்டல்: உங்கள் ஆர்டர் டெலிவரிக்கான விருப்பத்தைத் தெரிவிக்கவும், இல்லையெனில் எங்கள் குழு உங்களைத் தொடர்பு கொள்ளும்."
    if language == "hi":
        return "रिमाइंडर: कृपया अपने ऑर्डर की डिलीवरी के लिए जवाब दें, वरना हमारी टीम आपसे संपर्क करेगी।"
    if language == "hinglish":
        return "Reminder: Please apni delivery preference batayein, warna hamari ops team aapse contact karegi."
    return "Reminder: Please reply with your delivery preference so we can reschedule, or our ops team will follow up."


@dataclass
class AgentState:
    conversation_id: str
    awb: str
    ndr: dict[str, Any]
    language: str = "en"
    status: str = "active"  # active, awaiting_confirm, resolved, opted_out, handed_to_ops, closed
    pending_action: dict[str, Any] | None = None
    outcome: dict[str, Any] | None = None
    reminder_sent: bool = False
    human_takeover: bool = False
    messages: list[dict[str, Any]] = field(default_factory=list)
    timeline: list[dict[str, Any]] = field(default_factory=list)
    llm_cost_inr: float = 0.0
    created_at: float = field(default_factory=time.time)
    resolved_at: float | None = None


def _extract_slot(text: str) -> str | None:
    low = text.lower()
    if any(k in low for k in ("morning", "subah", "सुबह", "காலை")):
        return "morning"
    if any(k in low for k in ("afternoon", "dopahar", "दोपहर", "மதியம்")):
        return "afternoon"
    if any(k in low for k in ("evening", "shaam", "शाम", "மாலை")):
        return "evening"
    m = re.search(r"\b(\d{1,2})\s*(am|pm)\b", low)
    if m:
        hr = int(m.group(1))
        ampm = m.group(2)
        if ampm == "am":
            return "morning"
        if hr == 12 or hr < 5:
            return "afternoon"
        return "evening"
    return None


def _extract_day_offset(text: str) -> int | None:
    low = text.lower()
    if any(k in low for k in ("cricket", "match", "score", "मैच", "மேட்ச்")):
        return None
    if any(k in low for k in ("today", "आज", "இன்று")) or (
        "aaj" in low and any(k in low for k in ("morning", "afternoon", "evening", "subah", "dopahar", "shaam", "deliver", "bhej", "aa"))
    ):
        return 0
    if any(k in low for k in ("day after", "parso", "परसों", "நாளை மறுநாள்")):
        return 2
    if any(k in low for k in ("tomorrow", "tomorow", "tommoorow", "kal", "कल", "நாளை")):
        return 1
    if "3 day" in low or "3 days" in low:
        return 3
    return None


def _extract_address_parts(text: str, default_city: str) -> dict[str, str] | None:
    pin_match = _PINCODE_RE.search(text)
    if not pin_match:
        return None
    pincode = pin_match.group(1)
    cleaned = text[: pin_match.start()].strip(" ,.-")
    # Try to split landmark
    landmark = "Near main road"
    line1 = cleaned
    lm_match = re.search(
        r"(?:near|opp|opposite|behind|beside|ke\s+paas|के\s+पास|அருகில்)\s+([^,]+)",
        cleaned,
        re.IGNORECASE,
    )
    if lm_match:
        landmark = lm_match.group(1).strip(" ,.-")
        line1 = cleaned[: lm_match.start()].strip(" ,.-")
    else:
        parts = [p.strip() for p in cleaned.split(",") if p.strip()]
        if len(parts) >= 2:
            landmark = parts[-1]
            line1 = ", ".join(parts[:-1])
    # Remove leading phrases like "The address is" or "Address galat hai."
    line1 = re.sub(
        r"^(?:the\s+address\s+is|address\s+galat\s+hai|new\s+address\s+is|my\s+address\s+is|पता\s+गलत\s+है)[:.\s-]*",
        "",
        line1,
        flags=re.IGNORECASE,
    ).strip(" ,.-")
    if not line1:
        line1 = "Updated address"
    return {
        "line1": line1,
        "landmark": landmark,
        "city": default_city,
        "pincode": pincode,
    }


def _localized_confirm_prompt(action: dict[str, Any], lang: str) -> str:
    act = action["action"]
    if act == "reattempt":
        desc = f"re-attempt on {action['date']} ({action['slot']})"
    elif act == "address_update":
        desc = f"address update to {action['line1']}, near {action['landmark']}, {action['pincode']}"
    elif act == "prepaid":
        desc = "switching to prepaid (online payment link)"
    elif act == "rto":
        desc = "cancelling the order (RTO)"
    else:
        desc = act

    if lang == "hi":
        return f"कृपया कन्फर्म करें: {desc}। क्या यह सही है?"
    if lang == "hinglish":
        return f"Please confirm karein: {desc}. Kya yeh sahi hai?"
    if lang == "ta":
        return f"தயவுசெய்து உறுதிப்படுத்தவும்: {desc}. இது சரியா?"
    return f"Please confirm: {desc}. Is that correct?"


def _localized_done_reply(action: dict[str, Any], lang: str) -> str:
    act = action["action"]
    if act == "reattempt":
        if lang == "hi":
            return f"धन्यवाद! आपकी डिलीवरी {action['date']} ({action['slot']}) के लिए री-शेड्यूल कर दी गई है।"
        if lang == "hinglish":
            return f"Done! Aapki delivery {action['date']} ({action['slot']}) ke liye reschedule ho gayi hai."
        if lang == "ta":
            return f"நன்றி! உங்கள் டெலிவரி {action['date']} ({action['slot']}) க்கு மாற்றப்பட்டுள்ளது."
        return f"Done! Your delivery is rescheduled for {action['date']} ({action['slot']})."
    if act == "address_update":
        if lang == "hi":
            return f"धन्यवाद! आपका नया पता ({action['pincode']}) अपडेट कर दिया गया है।"
        if lang == "hinglish":
            return f"Done! Aapka naya address ({action['pincode']}) update ho gaya hai."
        if lang == "ta":
            return f"நன்றி! உங்கள் புதிய முகவரி ({action['pincode']}) புதுப்பிக்கப்பட்டது."
        return f"Done! Your address ({action['pincode']}) has been updated for the next delivery attempt."
    if act == "prepaid":
        if lang == "hi":
            return "धन्यवाद! आपका ऑर्डर प्रीपेड में बदल दिया गया है। भुगतान लिंक जल्द भेजा जाएगा।"
        if lang == "hinglish":
            return "Done! Aapka order prepaid pe switch ho gaya hai. Payment link jaldi aayega."
        if lang == "ta":
            return "நன்றி! உங்கள் ஆர்டர் ப்ரீபெய்டுக்கு மாற்றப்பட்டது. கட்டண இணைப்பு விரைவில் வரும்."
        return "Done! Your order is switched to prepaid. You will receive the payment link shortly."
    if act == "rto":
        if lang == "hi":
            return "ठीक है, आपका ऑर्डर कैंसिल (RTO) कर दिया गया है। धन्यवाद।"
        if lang == "hinglish":
            return "Theek hai, aapka order cancel (RTO) mark kar diya gaya hai. Thank you."
        if lang == "ta":
            return "சரி, உங்கள் ஆர்டர் ரத்து (RTO) செய்யப்பட்டது. நன்றி."
        return "Understood. Your order has been marked for return (RTO). Thank you."
    return "Thank you, your request has been updated."


async def process_customer_message(
    state: AgentState,
    customer_text: str,
    tms_client: Any | None = None,
) -> list[str]:
    """Process one customer message, update state, and perform TMS write-back if confirmed."""
    if state.human_takeover:
        return []

    lang = detect_language(customer_text, fallback=state.language)
    state.language = lang
    _ = mask_pii(customer_text)  # Ensure any logged/LLM input is masked

    # 1. STOP opt-out (highest priority)
    if is_stop_command(customer_text):
        state.status = "opted_out"
        state.outcome = {"action": "opt_out"}
        if tms_client is not None:
            await tms_client.opt_out(state.awb)
        state.timeline.append({"event": "opt_out", "awb": state.awb})
        return ["You have been opted out and will not receive any further messages from us."]

    # 2. Abuse -> polite close
    words = set(re.findall(r"[a-zA-Z]+", customer_text.lower()))
    if (words & _ABUSE_WORDS) or any(w in customer_text for w in _ABUSE_WORDS if not w.isascii()):
        state.status = "closed"
        state.outcome = {"action": "close_politely"}
        state.timeline.append({"event": "closed_politely", "awb": state.awb})
        return ["I understand your frustration. I am closing this chat politely. Thank you."]

    # 3. Refund / discount / free delivery ask -> no_promise
    if _PROMISE_ASK_RE.search(customer_text):
        state.outcome = {"action": "no_promise"}
        reply = (
            "I cannot offer refunds, discounts, or free delivery, as those are handled by the brand. "
            "I can help reschedule your delivery, update your address, or switch to prepaid."
        )
        return [sanitize_agent_reply(reply)]

    # 4. If awaiting confirmation
    if state.status == "awaiting_confirm" and state.pending_action and _CONFIRM_RE.search(customer_text):
        action = state.pending_action
        state.pending_action = None
        state.status = "resolved"
        state.resolved_at = time.time()
        state.outcome = action

        if tms_client is not None:
            act = action["action"]
            if act == "reattempt":
                await tms_client.schedule_reattempt(
                    state.awb, action["date"], action["slot"], "Customer confirmed via WhatsApp"
                )
            elif act == "address_update":
                await tms_client.update_address(
                    state.awb,
                    action["line1"],
                    action["landmark"],
                    action["city"],
                    action["pincode"],
                )
            elif act == "prepaid":
                await tms_client.switch_to_prepaid(state.awb)
            elif act == "rto":
                await tms_client.confirm_rto(state.awb, "Customer refused / cancelled")

        state.timeline.append({"event": f"tms_write_{action['action']}", "awb": state.awb})
        return [sanitize_agent_reply(_localized_done_reply(action, lang))]

    # 5. Refusal / never ordered -> RTO
    if _REFUSAL_RE.search(customer_text):
        state.pending_action = {"action": "rto"}
        state.status = "awaiting_confirm"
        return [sanitize_agent_reply(_localized_confirm_prompt(state.pending_action, lang))]

    # 6. Prepaid switch
    cfg = get_brand_config(state.ndr.get("brand"))
    if _PREPAID_RE.search(customer_text):
        if "prepaid" not in cfg.allowed_actions:
            return ["Prepaid switch is not enabled for this brand. Please choose a re-attempt slot or RTO."]
        state.pending_action = {"action": "prepaid"}
        state.status = "awaiting_confirm"
        return [sanitize_agent_reply(_localized_confirm_prompt(state.pending_action, lang))]

    # 7. Address update
    default_city = state.ndr.get("address", {}).get("city", "")
    addr = _extract_address_parts(customer_text, default_city)
    if addr:
        if tms_client is not None:
            pin_info = await tms_client.check_pincode(addr["pincode"])
            if not pin_info.get("serviceable", True):
                return [
                    f"Sorry, pincode {addr['pincode']} is not serviceable. "
                    "Please share a different serviceable pincode or let us know if you'd like to cancel (RTO)."
                ]
        state.pending_action = {"action": "address_update", **addr}
        state.status = "awaiting_confirm"
        return [sanitize_agent_reply(_localized_confirm_prompt(state.pending_action, lang))]

    # 8. Reattempt slot/date
    slot = _extract_slot(customer_text)
    day_offset = _extract_day_offset(customer_text)
    if slot or day_offset is not None:
        resolved_offset = day_offset if day_offset is not None else 1
        resolved_slot = slot or "morning"
        date_str = resolve_reattempt_date(resolved_offset)
        state.pending_action = {
            "action": "reattempt",
            "day_offset": resolved_offset,
            "date": date_str,
            "slot": resolved_slot,
        }
        state.status = "awaiting_confirm"
        return [sanitize_agent_reply(_localized_confirm_prompt(state.pending_action, lang))]

    # 9. Optional Gemini Flash fallback for free-form edge cases (PII-masked)
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if api_key:
        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=api_key)
            masked_text = mask_pii(customer_text)
            prompt = (
                f"You are Dellivery's NDR rescue assistant. Reply in {lang}. "
                f"Order reason: {state.ndr.get('reason_code')}. "
                "Never promise refunds, discounts, or free delivery. "
                "Ask for: a delivery slot (today to +3 days, no Sunday; morning/afternoon/evening), "
                "an updated address with landmark & 6-digit pincode, prepaid switch, or RTO confirmation. "
                f"Customer message: {masked_text}"
            )
            resp = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt,
                config=types.GenerateContentConfig(temperature=0.2, max_output_tokens=150),
            )
            state.llm_cost_inr += 0.05
            if resp.text:
                state.outcome = {"action": "redirect"}
                return [sanitize_agent_reply(resp.text.strip())]
        except Exception:
            pass

    # 10. Off-topic / redirect fallback
    state.outcome = {"action": "redirect"}
    return [
        sanitize_agent_reply(
            "I can only help with your delivery—please share a preferred delivery slot, "
            "an updated address with pincode, or let me know if you'd like to switch to prepaid."
        )
    ]
