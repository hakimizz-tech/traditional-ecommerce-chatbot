from __future__ import annotations

from typing import Protocol

from chatbot.domain.product import Variant
from chatbot.domain.stock import StockStatus


class InventoryPort(Protocol):
    async def get_variant_stock(
        self,
        sku: str,
        variant: str | None = None,
        location: str | None = None,
    ) -> tuple[Variant, StockStatus] | None: ...
