from __future__ import annotations

from fastapi import Header


async def extract_idempotency_key(
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> str | None:
    if not idempotency_key:
        return None
    cleaned = idempotency_key.strip()
    return cleaned or None
