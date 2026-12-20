from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from chatbot.application.ports.token_store import ActionTokenRecord
from chatbot.security.tokens import generate_action_token, hash_token

_ISSUE_LUA = """
local ttl = tonumber(ARGV[4])
redis.call('HSET', KEYS[1], 'session_id', ARGV[1], 'single_use', ARGV[2], 'data', ARGV[3])
redis.call('EXPIRE', KEYS[1], ttl)
redis.call('SADD', KEYS[2], ARGV[5])
local idx_ttl = redis.call('TTL', KEYS[2])
if idx_ttl < ttl then
    redis.call('EXPIRE', KEYS[2], ttl)
end
return 1
"""

_CONSUME_LUA = """
local owner = redis.call('HGET', KEYS[1], 'session_id')
if not owner or owner ~= ARGV[1] then
    return nil
end
local payload = redis.call('HGET', KEYS[1], 'data')
local single_use = redis.call('HGET', KEYS[1], 'single_use')
if single_use == '1' then
    redis.call('DEL', KEYS[1])
    redis.call('SREM', KEYS[2], ARGV[2])
end
return payload
"""

_REVOKE_BATCH_SIZE = 500


def _decode_str(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bytes):
        return value.decode("utf-8")
    return str(value)


class ValkeyTokenStore:
    def __init__(
        self,
        client: Any,
        token_prefix: str = "action_token:",
        session_index_prefix: str = "action_tokens:",
    ) -> None:
        self._client = client
        self._token_prefix = token_prefix
        self._session_index_prefix = session_index_prefix

    def _token_key(self, session_id: str, digest: str) -> str:
        return f"{self._token_prefix}{{{session_id}}}:{digest}"

    def _index_key(self, session_id: str) -> str:
        return f"{self._session_index_prefix}{{{session_id}}}:index"

    async def issue(
        self,
        session_id: str,
        node_id: str,
        action: str,
        object_id: str | None = None,
        single_use: bool = True,
        ttl_seconds: int = 1800,
    ) -> str:
        cleaned_session = session_id.strip()
        cleaned_node = node_id.strip()
        cleaned_action = action.strip()
        if not cleaned_session or not cleaned_node or not cleaned_action:
            raise ValueError("session_id, node_id, and action must not be empty")

        raw_token = generate_action_token()
        digest = hash_token(raw_token)
        payload = json.dumps(
            {
                "session_id": cleaned_session,
                "node_id": cleaned_node,
                "action": cleaned_action,
                "object_id": object_id,
                "single_use": single_use,
            },
            separators=(",", ":"),
        )
        ttl = max(1, ttl_seconds)
        await self._client.eval(
            _ISSUE_LUA,
            2,
            self._token_key(cleaned_session, digest),
            self._index_key(cleaned_session),
            cleaned_session,
            "1" if single_use else "0",
            payload,
            str(ttl),
            digest,
        )
        return raw_token

    async def consume(self, token: str, session_id: str) -> ActionTokenRecord | None:
        cleaned_token = token.strip()
        cleaned_session = session_id.strip()
        if not cleaned_token or not cleaned_session:
            return None

        digest = hash_token(cleaned_token)
        raw = await self._client.eval(
            _CONSUME_LUA,
            2,
            self._token_key(cleaned_session, digest),
            self._index_key(cleaned_session),
            cleaned_session,
            digest,
        )
        decoded = _decode_str(raw)
        if not decoded:
            return None

        try:
            data = json.loads(decoded)
        except json.JSONDecodeError:
            return None
        if not isinstance(data, Mapping):
            return None

        node_id = _decode_str(data.get("node_id"))
        action = _decode_str(data.get("action"))
        if not node_id or not action:
            return None

        return ActionTokenRecord(
            token=cleaned_token,
            session_id=cleaned_session,
            node_id=node_id,
            action=action,
            object_id=_decode_str(data.get("object_id")),
            single_use=bool(data.get("single_use", True)),
        )

    async def revoke_for_session(self, session_id: str) -> None:
        cleaned_session = session_id.strip()
        if not cleaned_session:
            return

        index_key = self._index_key(cleaned_session)
        members = await self._client.smembers(index_key)
        digests = [d for m in (members or ()) if (d := _decode_str(m))]
        for idx in range(0, len(digests), _REVOKE_BATCH_SIZE):
            chunk = digests[idx : idx + _REVOKE_BATCH_SIZE]
            token_keys = [self._token_key(cleaned_session, d) for d in chunk]
            await self._client.delete(*token_keys)
        await self._client.delete(index_key)
