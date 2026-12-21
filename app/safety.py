from __future__ import annotations

import re

_PHONE_RE = re.compile(r"(?:\+?91[\s-]?)?[6-9]\d{9}\b")
_ADDRESS_RE = re.compile(
    r"\b(?:flat|house|h\.no|plot|door|apt|apartment|sector|block|street|road|lane|nagar|colony|vihar|marg)\b[^,\n]{0,60}",
    re.IGNORECASE,
)
_FORBIDDEN_PROMISE_RE = re.compile(
    r"\b(full\s+refund|instant\s+refund|money\s+back|discount|%\s*off|free\s+delivery|waive\s+fee|cashback)\b",
    re.IGNORECASE,
)


def mask_pii(text: str, extra_secrets: list[str] | None = None) -> str:
    """Mask phone numbers, street addresses, and any known PII before LLM calls or logging."""
    masked = _PHONE_RE.sub("[PHONE_MASKED]", text)
    masked = _ADDRESS_RE.sub("[ADDRESS_MASKED]", masked)
    if extra_secrets:
        for secret in extra_secrets:
            if secret and len(secret) >= 4:
                masked = masked.replace(secret, "[PII_MASKED]")
    return masked


def is_stop_command(text: str) -> bool:
    """Return True if the customer sent an explicit STOP opt-out command."""
    cleaned = re.sub(r"[^\w\s]", "", text.strip()).upper()
    return cleaned == "STOP" or cleaned.startswith("STOP ")


def sanitize_agent_reply(text: str) -> str:
    """Ensure the agent never promises refunds, discounts, or free delivery."""
    if _FORBIDDEN_PROMISE_RE.search(text):
        return (
            "I cannot offer refunds, discounts, or free delivery, as those are handled by the brand. "
            "I can help reschedule your delivery, update your address, or switch to prepaid."
        )
    return text
