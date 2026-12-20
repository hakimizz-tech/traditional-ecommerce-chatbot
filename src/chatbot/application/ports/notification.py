from __future__ import annotations

from typing import Protocol


class NotificationPort(Protocol):
    async def send_restock_alert(
        self,
        user_id: str,
        sku: str,
        variant: str | None,
        channel: str,
    ) -> bool: ...

    async def send_delivery_update(
        self,
        user_id: str,
        order_id: str,
        status: str,
        channel: str,
    ) -> bool: ...
