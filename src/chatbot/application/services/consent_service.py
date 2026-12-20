from __future__ import annotations

from collections.abc import Sequence

from chatbot.application.ports.clock import Clock
from chatbot.application.ports.consent_repo import ConsentRepository
from chatbot.application.ports.restock_repo import RestockRepository
from chatbot.domain.consent import ConsentPurpose, ConsentRecord


class ConsentService:
    def __init__(
        self,
        consent_repo: ConsentRepository,
        restock_repo: RestockRepository,
        clock: Clock,
        policy_version: str = "2026-12",
    ) -> None:
        self._consent_repo = consent_repo
        self._restock_repo = restock_repo
        self._clock = clock
        self._policy_version = policy_version

    async def grant(self, user_id: str, purpose: ConsentPurpose, channel: str) -> ConsentRecord:
        record = ConsentRecord(
            user_id=user_id,
            purpose=purpose,
            granted_at=self._clock.now(),
            withdrawn_at=None,
            policy_version=self._policy_version,
            channel=channel,
        )
        await self._consent_repo.record_grant(record)
        return record

    async def withdraw(self, user_id: str, purpose: ConsentPurpose) -> None:
        await self._consent_repo.record_withdrawal(user_id=user_id, purpose=purpose)

    async def list_for_user(self, user_id: str) -> Sequence[ConsentRecord]:
        return await self._consent_repo.list_for_user(user_id=user_id)

    async def has_active_consent(self, user_id: str, purpose: ConsentPurpose) -> bool:
        records = await self._consent_repo.list_for_user(user_id=user_id)
        for record in reversed(records):
            if record.purpose == purpose:
                return record.withdrawn_at is None
        return False

    async def delete_user_data(self, user_id: str) -> dict[str, int]:
        consents_deleted = await self._consent_repo.delete_for_user(user_id=user_id)
        restocks_deleted = await self._restock_repo.delete_for_user(user_id=user_id)
        return {"consents_deleted": consents_deleted, "restocks_deleted": restocks_deleted}
