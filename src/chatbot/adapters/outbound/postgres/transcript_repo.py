from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import delete, func, select
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from chatbot.adapters.outbound.postgres.models import ChatTranscriptRow
from chatbot.security.pii import redact_text


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class PostgresTranscriptRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def append_redacted(
        self,
        session_id: str,
        node_id: str,
        flow_version: str,
        sender: str,
        redacted_payload: str,
        created_at: datetime,
    ) -> None:
        row = ChatTranscriptRow(
            session_id=session_id,
            node_id=node_id,
            flow_version=flow_version,
            sender=sender,
            redacted_payload=redact_text(redacted_payload),
            created_at=_ensure_utc(created_at),
        )
        async with self._session_factory() as session:
            session.add(row)
            await session.commit()

    async def purge_before(self, cutoff: datetime, dry_run: bool = False) -> int:
        cutoff_utc = _ensure_utc(cutoff)
        if dry_run:
            count_stmt = (
                select(func.count())
                .select_from(ChatTranscriptRow)
                .where(ChatTranscriptRow.created_at < cutoff_utc)
            )
            async with self._session_factory() as session:
                total = (await session.execute(count_stmt)).scalar_one()
            return int(total)

        del_stmt = delete(ChatTranscriptRow).where(ChatTranscriptRow.created_at < cutoff_utc)
        async with self._session_factory() as session:
            result = await session.execute(del_stmt)
            await session.commit()
        if isinstance(result, CursorResult):
            return int(result.rowcount or 0)
        return 0
