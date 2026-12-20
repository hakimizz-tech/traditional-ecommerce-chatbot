from __future__ import annotations

import re

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\w)(?:\+?254|0)?[17]\d{8}(?!\w)")
_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9\-._~+/]+=*")
_TOKEN_RE = re.compile(r"\btok_[A-Za-z0-9\-_]{8,}\b")


def redact_text(text: str) -> str:
    if not text:
        return text
    cleaned = _BEARER_RE.sub("Bearer [REDACTED]", text)
    cleaned = _TOKEN_RE.sub("tok_[REDACTED]", cleaned)
    cleaned = _EMAIL_RE.sub("[EMAIL]", cleaned)
    cleaned = _PHONE_RE.sub("[PHONE]", cleaned)
    return cleaned


def mask_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone)
    if len(digits) <= 4:
        return "****"
    return f"{'*' * (len(digits) - 4)}{digits[-4:]}"
