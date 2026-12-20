from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from chatbot.adapters.outbound.http.base_client import ResilientHttpClient
from chatbot.domain.product import Category, FilterSet, Product, Variant


def _optional_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _parse_variant(raw: Mapping[str, Any], default_sku: str) -> Variant | None:
    variant_id = _optional_str(raw.get("variant_id") or raw.get("id"))
    if not variant_id:
        return None
    return Variant(
        sku=_optional_str(raw.get("sku")) or default_sku,
        variant_id=variant_id,
        size=_optional_str(raw.get("size")),
        colour=_optional_str(raw.get("colour") or raw.get("color")),
    )


def _parse_product(raw: Mapping[str, Any]) -> Product | None:
    sku = _optional_str(raw.get("sku"))
    name = _optional_str(raw.get("name"))
    if not sku or not name:
        return None

    variants_raw = raw.get("variants")
    variants: list[Variant] = []
    if isinstance(variants_raw, list):
        for item in variants_raw:
            if isinstance(item, Mapping):
                parsed = _parse_variant(item, default_sku=sku)
                if parsed is not None:
                    variants.append(parsed)

    return Product(
        sku=sku,
        name=name,
        category=_optional_str(raw.get("category")) or "",
        brand=_optional_str(raw.get("brand")),
        price=_optional_float(raw.get("price")),
        currency=_optional_str(raw.get("currency")) or "KES",
        variants=tuple(variants),
    )


def _filter_params(filters: FilterSet) -> dict[str, Any]:
    params: dict[str, Any] = {
        "page": max(1, filters.page),
        "page_size": max(1, filters.page_size),
    }
    if filters.category:
        params["category"] = filters.category
    if filters.brand:
        params["brand"] = filters.brand
    if filters.price_range:
        params["price_range"] = filters.price_range
    if filters.size:
        params["size"] = filters.size
    if filters.colour:
        params["colour"] = filters.colour
    if filters.sort_by:
        params["sort_by"] = filters.sort_by
    return params


class HttpCatalogClient:
    def __init__(self, http: ResilientHttpClient) -> None:
        self._http = http

    async def list_categories(self, parent_id: str | None = None) -> Sequence[Category]:
        params = {"parent_id": parent_id} if parent_id else None
        data = await self._http.request_json("GET", "/catalog/categories", params=params)
        if not isinstance(data, Mapping):
            return []

        raw_items = data.get("categories")
        if not isinstance(raw_items, list):
            return []

        categories: list[Category] = []
        for item in raw_items:
            if not isinstance(item, Mapping):
                continue
            category_id = _optional_str(item.get("category_id") or item.get("id"))
            name = _optional_str(item.get("name"))
            if not category_id or not name:
                continue
            categories.append(
                Category(
                    category_id=category_id,
                    name=name,
                    parent_id=_optional_str(item.get("parent_id")),
                )
            )
        return categories

    async def search_products(self, filters: FilterSet) -> tuple[Sequence[Product], int]:
        data = await self._http.request_json(
            "GET",
            "/catalog/products",
            params=_filter_params(filters),
        )
        if not isinstance(data, Mapping):
            return ([], 0)

        raw_items = data.get("items")
        if not isinstance(raw_items, list):
            raw_items = data.get("products")
        if not isinstance(raw_items, list):
            return ([], 0)

        products: list[Product] = []
        for item in raw_items:
            if isinstance(item, Mapping):
                parsed = _parse_product(item)
                if parsed is not None:
                    products.append(parsed)

        raw_total = data.get("total", len(products))
        try:
            total = max(len(products), int(raw_total))
        except (TypeError, ValueError):
            total = len(products)
        return (products, total)

    async def autocomplete(self, query: str, limit: int = 5) -> Sequence[Product]:
        cleaned = query.strip()
        if not cleaned:
            return []
        data = await self._http.request_json(
            "GET",
            "/catalog/autocomplete",
            params={"q": cleaned, "limit": max(1, min(limit, 10))},
        )
        if not isinstance(data, Mapping):
            return []

        raw_items = data.get("items")
        if not isinstance(raw_items, list):
            raw_items = data.get("products")
        if not isinstance(raw_items, list):
            return []

        products: list[Product] = []
        for item in raw_items:
            if isinstance(item, Mapping):
                parsed = _parse_product(item)
                if parsed is not None:
                    products.append(parsed)
        return products

    async def relaxation_suggestions(self, filters: FilterSet) -> Sequence[str]:
        data = await self._http.request_json(
            "GET",
            "/catalog/relaxations",
            params=_filter_params(filters),
        )
        if not isinstance(data, Mapping):
            return []

        raw_items = data.get("suggestions")
        if not isinstance(raw_items, list):
            return []

        return [str(item).strip() for item in raw_items if str(item).strip()]
