from __future__ import annotations

from collections.abc import Sequence

from chatbot.application.ports.clock import Clock
from chatbot.application.ports.consent_repo import ConsentRepository
from chatbot.application.ports.restock_repo import RestockRepository
from chatbot.application.ports.session_store import SessionStore, UserSessionIndex
from chatbot.application.ports.token_store import TokenStore
from chatbot.domain.consent import ConsentPurpose, ConsentRecord


class ConsentService:
    def __init__(
        self,
        consent_repo: ConsentRepository,
        restock_repo: RestockRepository,
        clock: Clock,
        policy_version: str = "2026-12",
        session_store: SessionStore | None = None,
        session_index: UserSessionIndex | None = None,
        token_store: TokenStore | None = None,
    ) -> None:
        self._consent_repo = consent_repo
        self._restock_repo = restock_repo
        self._clock = clock
        self._policy_version = policy_version
        self._session_store = session_store
        self._session_index = session_index
        self._token_store = token_store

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

    async def delete_user_data(
        self,
        user_id: str,
        session_id: str | None = None,
    ) -> dict[str, int]:
        consents_deleted = await self._consent_repo.delete_for_user(user_id=user_id)
        restocks_deleted = await self._restock_repo.delete_for_user(user_id=user_id)

        indexed_ids: set[str] = set()
        candidates: list[str] = []
        if self._session_index is not None:
            for sid in await self._session_index.list_for_user(user_id):
                cleaned = sid.strip()
                if cleaned and cleaned not in indexed_ids:
                    indexed_ids.add(cleaned)
                    candidates.append(cleaned)

        if session_id and session_id.strip():
            explicit_sid = session_id.strip()
            if explicit_sid not in indexed_ids:
                candidates.append(explicit_sid)

        sessions_deleted = 0
        for sid in candidates:
            if self._session_store is not None:
                existing = await self._session_store.get(sid)
                if existing is not None and existing.user_id != user_id:
                    continue
                if self._token_store is not None and (existing is not None or sid in indexed_ids):
                    await self._token_store.revoke_for_session(sid)
                if existing is not None:
                    await self._session_store.delete(sid)
                    sessions_deleted += 1
            elif self._token_store is not None and sid in indexed_ids:
                await self._token_store.revoke_for_session(sid)

        if self._session_index is not None:
            await self._session_index.remove_user_index(user_id)

        return {
            "consents_deleted": consents_deleted,
            "restocks_deleted": restocks_deleted,
            "sessions_deleted": sessions_deleted,
        }
