from __future__ import annotations

import json
from collections.abc import Sequence

from chatbot.application.ports.cache import CachePort
from chatbot.application.ports.catalog import CatalogPort
from chatbot.application.ports.metrics import MetricsPort
from chatbot.domain.product import Category, FilterSet, Product


class CatalogService:
    def __init__(
        self,
        catalog: CatalogPort,
        cache: CachePort,
        metrics: MetricsPort | None = None,
        cache_ttl_seconds: int = 3600,
        max_page_size: int = 20,
    ) -> None:
        self._catalog = catalog
        self._cache = cache
        self._metrics = metrics
        self._cache_ttl_seconds = cache_ttl_seconds
        self._max_page_size = max_page_size

    async def list_categories(self, parent_id: str | None = None) -> Sequence[Category]:
        cache_key = f"catalog:categories:{parent_id or 'root'}"
        cached = await self._cache.get(cache_key)
        if cached:
            if self._metrics:
                self._metrics.increment("catalog.cache_hit", tags={"kind": "categories"})
            raw_items = json.loads(cached)
            return [Category(**item) for item in raw_items]

        categories = await self._catalog.list_categories(parent_id=parent_id)
        payload = json.dumps([{"category_id": c.category_id, "name": c.name, "parent_id": c.parent_id} for c in categories])
        await self._cache.set(cache_key, payload, ttl_seconds=self._cache_ttl_seconds, jitter_seconds=60)
        return categories

    async def search_products(self, filters: FilterSet) -> tuple[Sequence[Product], int]:
        capped_size = min(max(1, filters.page_size), self._max_page_size)
        bounded = FilterSet(
            category=filters.category,
            brand=filters.brand,
            price_range=filters.price_range,
            size=filters.size,
            colour=filters.colour,
            sort_by=filters.sort_by,
            page=max(1, filters.page),
            page_size=capped_size,
        )
        return await self._catalog.search_products(bounded)

    async def autocomplete(self, query: str, limit: int = 5) -> Sequence[Product]:
        cleaned = query.strip()
        if not cleaned:
            return []
        return await self._catalog.autocomplete(cleaned, limit=min(max(1, limit), 10))

    async def relaxation_suggestions(self, filters: FilterSet) -> Sequence[str]:
        return await self._catalog.relaxation_suggestions(filters)
