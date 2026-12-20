from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from chatbot.adapters.outbound.postgres.models import HandoffTicketRow
from chatbot.domain.handoff import HandoffReason, HandoffTicket


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class PostgresHandoffRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def save(self, ticket: HandoffTicket) -> None:
        stmt = (
            pg_insert(HandoffTicketRow)
            .values(
                ticket_id=ticket.ticket_id,
                session_id=ticket.session_id,
                reason=ticket.reason.value,
                status=ticket.status,
                created_at=_ensure_utc(ticket.created_at),
            )
            .on_conflict_do_update(
                index_elements=["ticket_id"],
                set_={
                    "reason": ticket.reason.value,
                    "status": ticket.status,
                },
            )
        )
        async with self._session_factory() as session:
            await session.execute(stmt)
            await session.commit()

    async def get_by_session(self, session_id: str) -> HandoffTicket | None:
        stmt = (
            select(HandoffTicketRow)
            .where(HandoffTicketRow.session_id == session_id)
            .order_by(HandoffTicketRow.created_at.desc())
            .limit(1)
        )
        async with self._session_factory() as session:
            row = (await session.execute(stmt)).scalar_one_or_none()
        if row is None:
            return None
        return HandoffTicket(
            ticket_id=row.ticket_id,
            session_id=row.session_id,
            reason=HandoffReason(row.reason),
            status=row.status,
            created_at=row.created_at,
        )
