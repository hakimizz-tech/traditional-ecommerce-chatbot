from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol

from chatbot.domain.shipment import Shipment


class CourierPort(Protocol):
    async def get_shipment(self, order_id: str, owner_id: str | None = None) -> Shipment | None: ...

    async def parse_webhook_event(self, payload: Mapping[str, Any]) -> Shipment | None: ...

    async def poll_shipment(self, tracking_number: str) -> Shipment | None: ...
