from __future__ import annotations

from typing import Protocol

from chatbot.domain.handoff import HandoffTicket


class HandoffRepository(Protocol):
    async def save(self, ticket: HandoffTicket) -> None: ...

    async def get_by_session(self, session_id: str) -> HandoffTicket | None: ...
