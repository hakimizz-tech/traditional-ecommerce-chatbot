from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import delete, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from chatbot.adapters.outbound.postgres.models import ConsentRecordRow
from chatbot.domain.consent import ConsentPurpose, ConsentRecord


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class PostgresConsentRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def record_grant(self, record: ConsentRecord) -> None:
        row = ConsentRecordRow(
            user_id=record.user_id,
            purpose=record.purpose.value,
            granted_at=_ensure_utc(record.granted_at),
            withdrawn_at=_ensure_utc(record.withdrawn_at) if record.withdrawn_at else None,
            policy_version=record.policy_version,
            channel=record.channel,
        )
        async with self._session_factory() as session:
            session.add(row)
            await session.commit()

    async def record_withdrawal(self, user_id: str, purpose: ConsentPurpose) -> None:
        stmt = (
            update(ConsentRecordRow)
            .where(
                ConsentRecordRow.user_id == user_id,
                ConsentRecordRow.purpose == purpose.value,
                ConsentRecordRow.withdrawn_at.is_(None),
            )
            .values(withdrawn_at=datetime.now(UTC))
        )
        async with self._session_factory() as session:
            await session.execute(stmt)
            await session.commit()

    async def list_for_user(self, user_id: str) -> Sequence[ConsentRecord]:
        stmt = (
            select(ConsentRecordRow)
            .where(ConsentRecordRow.user_id == user_id)
            .order_by(ConsentRecordRow.granted_at.asc(), ConsentRecordRow.id.asc())
        )
        async with self._session_factory() as session:
            rows = (await session.execute(stmt)).scalars().all()
        return [
            ConsentRecord(
                user_id=row.user_id,
                purpose=ConsentPurpose(row.purpose),
                granted_at=row.granted_at,
                withdrawn_at=row.withdrawn_at,
                policy_version=row.policy_version,
                channel=row.channel,
            )
            for row in rows
        ]

    async def delete_for_user(self, user_id: str) -> int:
        stmt = delete(ConsentRecordRow).where(ConsentRecordRow.user_id == user_id)
        async with self._session_factory() as session:
            result = await session.execute(stmt)
            await session.commit()
        if isinstance(result, CursorResult):
            return int(result.rowcount or 0)
        return 0
