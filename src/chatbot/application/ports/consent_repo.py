from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from chatbot.domain.consent import ConsentPurpose, ConsentRecord


class ConsentRepository(Protocol):
    async def record_grant(self, record: ConsentRecord) -> None: ...

    async def record_withdrawal(self, user_id: str, purpose: ConsentPurpose) -> None: ...

    async def list_for_user(self, user_id: str) -> Sequence[ConsentRecord]: ...

    async def delete_for_user(self, user_id: str) -> int: ...
