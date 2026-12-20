from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from chatbot.domain.restock import RestockSubscription


class RestockRepository(Protocol):
    async def subscribe(self, subscription: RestockSubscription) -> bool: ...

    async def list_due(self, limit: int = 100) -> Sequence[RestockSubscription]: ...

    async def mark_notified(self, sub_id: str) -> None: ...

    async def delete_for_user(self, user_id: str) -> int: ...
