from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from chatbot.adapters.outbound.postgres.models import WebhookEventRow


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class PostgresWebhookEventRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def record(
        self,
        event_id: str,
        provider: str,
        body_hash: str,
        received_at: datetime,
    ) -> bool:
        stmt = (
            pg_insert(WebhookEventRow)
            .values(
                event_id=event_id,
                provider=provider,
                body_hash=body_hash,
                received_at=_ensure_utc(received_at),
                processed_at=None,
            )
            .on_conflict_do_nothing(index_elements=["event_id"])
            .returning(WebhookEventRow.event_id)
        )
        async with self._session_factory() as session:
            inserted_id = (await session.execute(stmt)).scalar_one_or_none()
            await session.commit()
        return inserted_id is not None

    async def mark_processed(self, event_id: str, processed_at: datetime) -> None:
        stmt = (
            update(WebhookEventRow)
            .where(WebhookEventRow.event_id == event_id)
            .values(processed_at=_ensure_utc(processed_at))
        )
        async with self._session_factory() as session:
            await session.execute(stmt)
            await session.commit()

    async def exists(self, event_id: str) -> bool:
        stmt = select(WebhookEventRow.event_id).where(WebhookEventRow.event_id == event_id).limit(1)
        async with self._session_factory() as session:
            found = (await session.execute(stmt)).scalar_one_or_none()
        return found is not None
