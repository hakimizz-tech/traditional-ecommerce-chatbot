from __future__ import annotations

from typing import Any

_ALLOW_LUA = """
local limit = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
if limit <= 0 or window <= 0 then
    return 0
end
local current = tonumber(redis.call('GET', KEYS[1]) or '0')
if current >= limit then
    if redis.call('TTL', KEYS[1]) < 0 then
        redis.call('EXPIRE', KEYS[1], window)
    end
    return 0
end
local updated = redis.call('INCR', KEYS[1])
if updated == 1 or redis.call('TTL', KEYS[1]) < 0 then
    redis.call('EXPIRE', KEYS[1], window)
end
return 1
"""


class ValkeyRateLimiter:
    def __init__(self, client: Any, key_prefix: str = "ratelimit:") -> None:
        self._client = client
        self._key_prefix = key_prefix

    def _key(self, key: str) -> str:
        cleaned = key.strip()
        if not cleaned:
            raise ValueError("Rate limit key must not be empty")
        return f"{self._key_prefix}{cleaned}"

    async def allow(self, key: str, limit: int, window_seconds: int) -> bool:
        if limit <= 0 or window_seconds <= 0:
            return False
        result = await self._client.eval(
            _ALLOW_LUA,
            1,
            self._key(key),
            str(limit),
            str(window_seconds),
        )
        return bool(int(result))

    async def remaining(self, key: str, limit: int, window_seconds: int) -> int:
        if limit <= 0 or window_seconds <= 0:
            return 0
        raw = await self._client.get(self._key(key))
        if raw is None:
            return limit
        try:
            used = int(raw)
        except (TypeError, ValueError):
            return 0
        return max(0, limit - used)
