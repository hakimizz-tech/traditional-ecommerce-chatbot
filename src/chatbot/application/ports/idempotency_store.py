from __future__ import annotations

from typing import Protocol


class IdempotencyStore(Protocol):
    async def claim(self, key: str, ttl_seconds: int) -> bool: ...
