from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from chatbot.domain.order import Order, OrderSummary


class OrdersPort(Protocol):
    async def list_recent_orders(self, owner_id: str, limit: int = 3) -> Sequence[OrderSummary]: ...

    async def get_order_for_owner(self, order_id: str, owner_id: str) -> Order | None: ...
