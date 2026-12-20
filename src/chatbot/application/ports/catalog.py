from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from chatbot.domain.product import Category, FilterSet, Product


class CatalogPort(Protocol):
    async def list_categories(self, parent_id: str | None = None) -> Sequence[Category]: ...

    async def search_products(self, filters: FilterSet) -> tuple[Sequence[Product], int]: ...

    async def autocomplete(self, query: str, limit: int = 5) -> Sequence[Product]: ...

    async def relaxation_suggestions(self, filters: FilterSet) -> Sequence[str]: ...
