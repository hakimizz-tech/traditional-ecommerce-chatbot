from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from chatbot.adapters.outbound.http.base_client import ResilientHttpClient
from chatbot.observability.logging import get_logger
from chatbot.security.pii import mask_phone

_logger = get_logger("chatbot.outbound.sms")
_KE_LOCAL_RE = re.compile(r"^0([17]\d{8})$")
_KE_INTL_RE = re.compile(r"^254([17]\d{8})$")
_E164_RE = re.compile(r"^\+[1-9]\d{7,14}$")
_ACCEPTED_STATUSES = frozenset({"sent", "queued", "accepted", "ok", "success"})


def normalize_phone_e164(raw_phone: str) -> str | None:
    compact = re.sub(r"[\s\-()]+", "", raw_phone.strip())
    if not compact:
        return None
    local_match = _KE_LOCAL_RE.match(compact)
    if local_match:
        return f"+254{local_match.group(1)}"
    intl_match = _KE_INTL_RE.match(compact)
    if intl_match:
        return f"+254{intl_match.group(1)}"
    if _E164_RE.match(compact):
        return compact
    return None


def _is_accepted(data: dict[str, Any] | list[Any] | None) -> bool:
    if data is None:
        return True
    if not isinstance(data, Mapping):
        return False
    for flag in ("accepted", "sent", "ok"):
        if isinstance(data.get(flag), bool):
            return bool(data[flag])
    raw_status = data.get("status")
    if isinstance(raw_status, str) and raw_status.strip():
        return raw_status.strip().lower() in _ACCEPTED_STATUSES
    return True


class HttpSmsGateway:
    def __init__(
        self,
        http: ResilientHttpClient,
        sender_id: str = "",
        send_path: str = "/messages",
        api_key: str = "",
    ) -> None:
        self._http = http
        self._sender_id = sender_id.strip()
        self._send_path = send_path.strip() or "/messages"
        self._api_key = api_key.strip()

    async def send(self, phone: str, text: str) -> bool:
        normalized_phone = normalize_phone_e164(phone)
        cleaned_text = text.strip()
        if normalized_phone is None or not cleaned_text:
            _logger.warning(
                "sms.invalid_request",
                extra={
                    "fields": {
                        "phone_valid": normalized_phone is not None,
                        "text_length": len(cleaned_text),
                    }
                },
            )
            return False

        payload: dict[str, Any] = {
            "to": normalized_phone,
            "message": cleaned_text,
        }
        if self._sender_id:
            payload["from"] = self._sender_id

        headers: dict[str, str] | None = None
        if self._api_key:
            headers = {"Authorization": f"Bearer {self._api_key}"}

        data = await self._http.request_json(
            "POST",
            self._send_path,
            json_body=payload,
            headers=headers,
            allow_not_found=False,
            allow_retry=False,
        )
        accepted = _is_accepted(data)
        _logger.info(
            "sms.dispatched",
            extra={
                "fields": {
                    "phone_masked": mask_phone(normalized_phone),
                    "text_length": len(cleaned_text),
                    "accepted": accepted,
                }
            },
        )
        return accepted
