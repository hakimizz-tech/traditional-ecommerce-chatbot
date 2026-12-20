from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from chatbot.domain.session import AuthScope, Session

_CAS_SAVE_LUA = """
local current_version = redis.call('HGET', KEYS[1], 'version')
local expected = tonumber(ARGV[1])
if not current_version then
    if expected ~= 0 then
        return 0
    end
else
    if tonumber(current_version) ~= expected then
        return 0
    end
end
redis.call('HSET', KEYS[1], 'data', ARGV[2], 'version', ARGV[3])
redis.call('EXPIRE', KEYS[1], tonumber(ARGV[4]))
return 1
"""

_INDEX_EXPIRE_LUA = """
local ttl = tonumber(ARGV[1])
local current_ttl = redis.call('TTL', KEYS[1])
if current_ttl < ttl then
    redis.call('EXPIRE', KEYS[1], ttl)
end
return 1
"""


def _decode_str(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bytes):
        return value.decode("utf-8")
    return str(value)


def _to_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    normalized = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    return normalized.astimezone(UTC).isoformat()


def _parse_datetime(value: Any) -> datetime | None:
    text = _decode_str(value)
    if not text or not text.strip():
        return None
    try:
        parsed = datetime.fromisoformat(text.strip())
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def _serialize_session(session: Session) -> str:
    auth_scope_payload: dict[str, Any] | None = None
    if session.auth_scope is not None:
        auth_scope_payload = {
            "guest_order_id": session.auth_scope.guest_order_id,
            "otp_verified_at": _to_iso(session.auth_scope.otp_verified_at),
        }
    payload: dict[str, Any] = {
        "session_id": session.session_id,
        "user_id": session.user_id,
        "flow_version": session.flow_version,
        "locale": session.locale,
        "version": session.version,
        "current_node": session.current_node,
        "history": list(session.history),
        "context": dict(session.context),
        "auth_scope": auth_scope_payload,
        "strike_count": session.strike_count,
        "retry_count": session.retry_count,
        "last_active": _to_iso(session.last_active),
    }
    return json.dumps(payload, separators=(",", ":"), default=str)


def _deserialize_session(raw: str) -> Session | None:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, Mapping):
        return None

    session_id = _decode_str(data.get("session_id"))
    flow_version = _decode_str(data.get("flow_version"))
    locale = _decode_str(data.get("locale"))
    current_node = _decode_str(data.get("current_node"))
    if not session_id or not flow_version or not locale or not current_node:
        return None

    raw_scope = data.get("auth_scope")
    auth_scope: AuthScope | None = None
    if isinstance(raw_scope, Mapping):
        auth_scope = AuthScope(
            guest_order_id=_decode_str(raw_scope.get("guest_order_id")),
            otp_verified_at=_parse_datetime(raw_scope.get("otp_verified_at")),
        )

    raw_history = data.get("history")
    history = tuple(str(item) for item in raw_history) if isinstance(raw_history, list) else ()

    raw_context = data.get("context")
    context = dict(raw_context) if isinstance(raw_context, Mapping) else {}

    return Session(
        session_id=session_id,
        user_id=_decode_str(data.get("user_id")),
        flow_version=flow_version,
        locale=locale,
        version=int(data.get("version", 0)),
        current_node=current_node,
        history=history,
        context=context,
        auth_scope=auth_scope,
        strike_count=int(data.get("strike_count", 0)),
        retry_count=int(data.get("retry_count", 0)),
        last_active=_parse_datetime(data.get("last_active")),
    )


class ValkeySessionStore:
    def __init__(
        self,
        client: Any,
        key_prefix: str = "session:",
        user_index_prefix: str = "user_sessions:",
    ) -> None:
        self._client = client
        self._key_prefix = key_prefix
        self._user_index_prefix = user_index_prefix

    def _key(self, session_id: str) -> str:
        cleaned = session_id.strip()
        if not cleaned:
            raise ValueError("session_id must not be empty")
        return f"{self._key_prefix}{cleaned}"

    def _user_index_key(self, user_id: str) -> str:
        cleaned = user_id.strip()
        if not cleaned:
            raise ValueError("user_id must not be empty")
        return f"{self._user_index_prefix}{cleaned}"

    async def get(self, session_id: str) -> Session | None:
        raw = await self._client.hget(self._key(session_id), "data")
        decoded = _decode_str(raw)
        if not decoded:
            return None
        return _deserialize_session(decoded)

    async def save_with_cas(
        self,
        session: Session,
        expected_version: int,
        ttl_seconds: int,
    ) -> bool:
        ttl = max(1, ttl_seconds)
        key = self._key(session.session_id)
        payload = _serialize_session(session)
        result = await self._client.eval(
            _CAS_SAVE_LUA,
            1,
            key,
            str(expected_version),
            payload,
            str(session.version),
            str(ttl),
        )
        saved = bool(int(result))
        if saved and session.user_id and session.user_id.strip():
            index_key = self._user_index_key(session.user_id)
            await self._client.sadd(index_key, session.session_id.strip())
            await self._client.eval(_INDEX_EXPIRE_LUA, 1, index_key, str(ttl))
        return saved

    async def delete(self, session_id: str) -> None:
        key = self._key(session_id)
        existing = await self.get(session_id)
        await self._client.delete(key)
        if existing is not None and existing.user_id and existing.user_id.strip():
            await self._client.srem(
                self._user_index_key(existing.user_id),
                session_id.strip(),
            )

    async def list_for_user(self, user_id: str) -> Sequence[str]:
        members = await self._client.smembers(self._user_index_key(user_id))
        return sorted(
            {
                cleaned
                for member in (members or ())
                if (decoded := _decode_str(member)) and (cleaned := decoded.strip())
            }
        )

    async def remove_user_index(self, user_id: str) -> None:
        await self._client.delete(self._user_index_key(user_id))
