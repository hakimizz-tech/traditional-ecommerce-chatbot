from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from chatbot.adapters.outbound.postgres.models import RestockSubscriptionRow
from chatbot.domain.restock import RestockSubscription


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class PostgresRestockRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def subscribe(self, subscription: RestockSubscription) -> bool:
        cleaned_variant = (
            subscription.variant.strip()
            if subscription.variant and subscription.variant.strip()
            else None
        )
        stmt = (
            pg_insert(RestockSubscriptionRow)
            .values(
                sub_id=subscription.sub_id,
                user_id=subscription.user_id,
                sku=subscription.sku,
                variant=cleaned_variant,
                variant_key=cleaned_variant or "",
                channel=subscription.channel,
                created_at=_ensure_utc(subscription.created_at),
                notified_at=(
                    _ensure_utc(subscription.notified_at) if subscription.notified_at else None
                ),
            )
            .on_conflict_do_nothing()
            .returning(RestockSubscriptionRow.sub_id)
        )
        async with self._session_factory() as session:
            inserted_id = (await session.execute(stmt)).scalar_one_or_none()
            await session.commit()
        return inserted_id is not None

    async def list_due(self, limit: int = 100) -> Sequence[RestockSubscription]:
        capped = max(1, limit)
        stmt = (
            select(RestockSubscriptionRow)
            .where(RestockSubscriptionRow.notified_at.is_(None))
            .order_by(RestockSubscriptionRow.created_at.asc())
            .limit(capped)
        )
        async with self._session_factory() as session:
            rows = (await session.execute(stmt)).scalars().all()
        return [
            RestockSubscription(
                sub_id=row.sub_id,
                user_id=row.user_id,
                sku=row.sku,
                variant=row.variant,
                channel=row.channel,
                created_at=row.created_at,
                notified_at=row.notified_at,
            )
            for row in rows
        ]

    async def mark_notified(self, sub_id: str) -> None:
        stmt = (
            update(RestockSubscriptionRow)
            .where(
                RestockSubscriptionRow.sub_id == sub_id,
                RestockSubscriptionRow.notified_at.is_(None),
            )
            .values(notified_at=datetime.now(UTC))
        )
        async with self._session_factory() as session:
            await session.execute(stmt)
            await session.commit()

    async def delete_for_user(self, user_id: str) -> int:
        stmt = delete(RestockSubscriptionRow).where(RestockSubscriptionRow.user_id == user_id)
        async with self._session_factory() as session:
            result = await session.execute(stmt)
            await session.commit()
        if isinstance(result, CursorResult):
            return int(result.rowcount or 0)
        return 0
