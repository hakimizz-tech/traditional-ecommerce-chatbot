from __future__ import annotations

import re

from fastapi import Header, HTTPException, status

MAX_IDEMPOTENCY_KEY_LEN = 128
_SAFE_IDEMPOTENCY_KEY_RE = re.compile(rf"\A[A-Za-z0-9._\-]{{1,{MAX_IDEMPOTENCY_KEY_LEN}}}\Z")


def validate_idempotency_key(raw_key: str | None) -> str | None:
    if raw_key is None:
        return None
    cleaned = raw_key.strip(" \t")
    if not cleaned:
        return None
    if not _SAFE_IDEMPOTENCY_KEY_RE.fullmatch(cleaned):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid Idempotency-Key header",
        )
    return cleaned


async def extract_idempotency_key(
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> str | None:
    return validate_idempotency_key(idempotency_key)
