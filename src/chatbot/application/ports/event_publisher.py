from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol


class EventPublisher(Protocol):
    async def publish_domain_event(self, event_type: str, payload: Mapping[str, Any]) -> None: ...

    async def enqueue_courier_event(self, event_id: str, payload: Mapping[str, Any]) -> None: ...
