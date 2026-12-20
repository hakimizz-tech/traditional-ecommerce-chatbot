from __future__ import annotations

from datetime import datetime
from typing import Protocol


class TranscriptRepository(Protocol):
    async def append_redacted(
        self,
        session_id: str,
        node_id: str,
        flow_version: str,
        sender: str,
        redacted_payload: str,
        created_at: datetime,
    ) -> None: ...

    async def purge_before(self, cutoff: datetime, dry_run: bool = False) -> int: ...
