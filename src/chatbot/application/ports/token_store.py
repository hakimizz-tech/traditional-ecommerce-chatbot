from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class ActionTokenRecord:
    token: str
    session_id: str
    node_id: str
    action: str
    object_id: str | None = None
    single_use: bool = True


class TokenStore(Protocol):
    async def issue(
        self,
        session_id: str,
        node_id: str,
        action: str,
        object_id: str | None = None,
        single_use: bool = True,
        ttl_seconds: int = 1800,
    ) -> str: ...

    async def consume(self, token: str, session_id: str) -> ActionTokenRecord | None: ...

    async def revoke_for_session(self, session_id: str) -> None: ...
