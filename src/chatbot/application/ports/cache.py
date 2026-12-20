from __future__ import annotations

from typing import Protocol


class CachePort(Protocol):
    async def get(self, key: str) -> str | None: ...

    async def set(self, key: str, value: str, ttl_seconds: int, jitter_seconds: int = 0) -> None: ...

    async def delete(self, key: str) -> None: ...
