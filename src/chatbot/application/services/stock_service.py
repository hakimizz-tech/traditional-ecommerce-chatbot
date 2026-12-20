from __future__ import annotations

import json
from datetime import datetime

from chatbot.application.ports.cache import CachePort
from chatbot.application.ports.inventory import InventoryPort
from chatbot.application.ports.metrics import MetricsPort
from chatbot.domain.errors import IntegrationUnavailable
from chatbot.domain.product import Variant
from chatbot.domain.stock import StockBand, StockStatus


class StockService:
    def __init__(
        self,
        inventory: InventoryPort,
        cache: CachePort,
        metrics: MetricsPort | None = None,
        cache_ttl_seconds: int = 45,
    ) -> None:
        self._inventory = inventory
        self._cache = cache
        self._metrics = metrics
        self._cache_ttl_seconds = cache_ttl_seconds

    async def check_variant_stock(
        self,
        sku: str,
        variant: str | None = None,
        location: str | None = None,
    ) -> tuple[Variant, StockStatus] | None:
        cache_key = f"stock:{sku}:{variant or 'default'}:{location or 'any'}"
        try:
            result = await self._inventory.get_variant_stock(sku=sku, variant=variant, location=location)
            if result is not None:
                found_variant, status = result
                payload = json.dumps(
                    {
                        "sku": found_variant.sku,
                        "variant_id": found_variant.variant_id,
                        "size": found_variant.size,
                        "colour": found_variant.colour,
                        "band": status.band.value,
                        "as_of": status.as_of.isoformat(),
                    }
                )
                await self._cache.set(cache_key, payload, ttl_seconds=self._cache_ttl_seconds, jitter_seconds=10)
            if self._metrics:
                self._metrics.increment("stock.checked", tags={"source": "live"})
            return result
        except IntegrationUnavailable:
            cached = await self._cache.get(cache_key)
            if cached:
                data = json.loads(cached)
                if self._metrics:
                    self._metrics.increment("stock.checked", tags={"source": "cache_fallback"})
                return (
                    Variant(
                        sku=data["sku"],
                        variant_id=data["variant_id"],
                        size=data.get("size"),
                        colour=data.get("colour"),
                    ),
                    StockStatus(
                        band=StockBand(data["band"]),
                        as_of=datetime.fromisoformat(data["as_of"]),
                    ),
                )
            raise
