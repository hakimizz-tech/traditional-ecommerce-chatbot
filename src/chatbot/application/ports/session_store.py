from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from chatbot.domain.session import Session


class SessionStore(Protocol):
    async def get(self, session_id: str) -> Session | None: ...

    async def save_with_cas(self, session: Session, expected_version: int, ttl_seconds: int) -> bool: ...

    async def delete(self, session_id: str) -> None: ...


class UserSessionIndex(Protocol):
    async def list_for_user(self, user_id: str) -> Sequence[str]: ...

    async def remove_user_index(self, user_id: str) -> None: ...
