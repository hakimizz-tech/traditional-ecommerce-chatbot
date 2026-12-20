from __future__ import annotations

from fastapi import Header


async def optional_user_id(
    authorization: str | None = Header(default=None),
) -> str | None:
    if not authorization:
        return None
    parts = authorization.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    return token or None
