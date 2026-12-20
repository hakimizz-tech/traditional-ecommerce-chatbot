from __future__ import annotations

import random
from typing import Any


def _decode_str(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bytes):
        return value.decode("utf-8")
    return str(value)


class ValkeyCache:
    def __init__(self, client: Any, key_prefix: str = "cache:") -> None:
        self._client = client
        self._key_prefix = key_prefix

    def _key(self, key: str) -> str:
        cleaned = key.strip()
        if not cleaned:
            raise ValueError("Cache key must not be empty")
        return f"{self._key_prefix}{cleaned}"

    async def get(self, key: str) -> str | None:
        raw = await self._client.get(self._key(key))
        return _decode_str(raw)

    async def set(
        self,
        key: str,
        value: str,
        ttl_seconds: int,
        jitter_seconds: int = 0,
    ) -> None:
        base_ttl = max(1, ttl_seconds)
        jitter = random.randint(0, jitter_seconds) if jitter_seconds > 0 else 0
        await self._client.set(self._key(key), value, ex=base_ttl + jitter)

    async def delete(self, key: str) -> None:
        await self._client.delete(self._key(key))
