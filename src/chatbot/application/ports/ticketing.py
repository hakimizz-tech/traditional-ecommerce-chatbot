from __future__ import annotations

from typing import Protocol

from chatbot.domain.handoff import HandoffReason, HandoffTicket


class TicketingPort(Protocol):
    async def create_ticket(
        self,
        session_id: str,
        reason: HandoffReason,
        redacted_transcript: str,
        idempotency_key: str,
    ) -> HandoffTicket: ...

    async def is_business_hours(self) -> bool: ...
