from __future__ import annotations

from datetime import datetime
from typing import Protocol


class WebhookEventRepository(Protocol):
    async def record(
        self,
        event_id: str,
        provider: str,
        body_hash: str,
        received_at: datetime,
    ) -> bool: ...

    async def mark_processed(self, event_id: str, processed_at: datetime) -> None: ...

    async def exists(self, event_id: str) -> bool: ...
