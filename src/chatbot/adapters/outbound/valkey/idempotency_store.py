from __future__ import annotations

from typing import Any


class ValkeyIdempotencyStore:
    def __init__(self, client: Any, key_prefix: str = "idempotency:") -> None:
        self._client = client
        self._key_prefix = key_prefix

    def _key(self, key: str) -> str:
        cleaned = key.strip()
        if not cleaned:
            raise ValueError("Idempotency key must not be empty")
        return f"{self._key_prefix}{cleaned}"

    async def claim(self, key: str, ttl_seconds: int) -> bool:
        result = await self._client.set(
            self._key(key),
            "1",
            nx=True,
            ex=max(1, ttl_seconds),
        )
        return bool(result)
