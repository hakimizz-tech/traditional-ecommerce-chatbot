from __future__ import annotations

from chatbot.application.ports.handoff_repo import HandoffRepository
from chatbot.application.ports.metrics import MetricsPort
from chatbot.application.ports.ticketing import TicketingPort
from chatbot.domain.handoff import HandoffReason, HandoffTicket
from chatbot.security.pii import redact_text


class HandoffService:
    def __init__(
        self,
        ticketing: TicketingPort,
        handoff_repo: HandoffRepository,
        metrics: MetricsPort | None = None,
    ) -> None:
        self._ticketing = ticketing
        self._handoff_repo = handoff_repo
        self._metrics = metrics

    async def escalate(
        self,
        session_id: str,
        reason: HandoffReason,
        transcript: str,
        idempotency_key: str,
    ) -> tuple[HandoffTicket, bool]:
        is_open = await self._ticketing.is_business_hours()
        safe_transcript = redact_text(transcript)
        ticket = await self._ticketing.create_ticket(
            session_id=session_id,
            reason=reason,
            redacted_transcript=safe_transcript,
            idempotency_key=idempotency_key,
        )
        await self._handoff_repo.save(ticket)
        if self._metrics:
            self._metrics.increment(
                "handoff.started",
                tags={"reason": reason.value, "business_hours": str(is_open).lower()},
            )
        return ticket, is_open
