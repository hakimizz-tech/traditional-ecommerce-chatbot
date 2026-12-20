from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

from chatbot.adapters.outbound.http.base_client import ResilientHttpClient
from chatbot.domain.errors import IntegrationUnavailable
from chatbot.domain.handoff import HandoffReason, HandoffTicket

_EAT = timezone(timedelta(hours=3), name="EAT")


def _optional_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _parse_datetime(value: Any) -> datetime:
    if isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.strip())
            return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
        except ValueError:
            pass
    return datetime.now(UTC)


class HttpTicketingClient:
    def __init__(
        self,
        http: ResilientHttpClient,
        business_hours_start: int = 8,
        business_hours_end: int = 20,
        business_days: frozenset[int] = frozenset({0, 1, 2, 3, 4, 5}),
    ) -> None:
        self._http = http
        self._business_hours_start = business_hours_start
        self._business_hours_end = business_hours_end
        self._business_days = business_days

    async def create_ticket(
        self,
        session_id: str,
        reason: HandoffReason,
        redacted_transcript: str,
        idempotency_key: str,
    ) -> HandoffTicket:
        payload = {
            "session_id": session_id,
            "reason": reason.value,
            "transcript": redacted_transcript,
        }
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key.strip() else None
        data = await self._http.request_json(
            "POST",
            "/tickets",
            json_body=payload,
            headers=headers,
            allow_not_found=False,
            allow_retry=bool(idempotency_key.strip()),
        )
        if not isinstance(data, Mapping):
            raise IntegrationUnavailable("Ticketing API returned invalid response")

        ticket_id = _optional_str(data.get("ticket_id") or data.get("id"))
        if not ticket_id:
            raise IntegrationUnavailable("Ticketing API response missing ticket_id")

        return HandoffTicket(
            ticket_id=ticket_id,
            session_id=session_id,
            reason=reason,
            status=_optional_str(data.get("status")) or "queued",
            created_at=_parse_datetime(data.get("created_at")),
        )

    async def is_business_hours(self) -> bool:
        try:
            data = await self._http.request_json("GET", "/availability")
            if isinstance(data, Mapping) and isinstance(data.get("open"), bool):
                return bool(data["open"])
        except IntegrationUnavailable:
            pass

        now_eat = datetime.now(_EAT)
        if now_eat.weekday() not in self._business_days:
            return False
        return self._business_hours_start <= now_eat.hour < self._business_hours_end
