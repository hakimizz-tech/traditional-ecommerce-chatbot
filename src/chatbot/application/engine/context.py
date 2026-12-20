from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

DEFAULT_LOCALE = "en-KE"
ALLOWED_FILTER_KEYS = frozenset({"price", "brand", "size", "colour", "sort"})


@dataclass(frozen=True, slots=True)
class ContextSnapshot:
    category: str | None = None
    filters: dict[str, str] = field(default_factory=dict)
    product_sku: str | None = None
    variant: str | None = None
    order_id: str | None = None
    page: int = 1
    last_query: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "filters": dict(self.filters),
            "product_sku": self.product_sku,
            "variant": self.variant,
            "order_id": self.order_id,
            "page": self.page,
            "last_query": self.last_query,
        }


def _optional_str(raw: Mapping[str, Any], key: str) -> str | None:
    value = raw.get(key)
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def read_context(raw: Mapping[str, Any] | None) -> ContextSnapshot:
    if not raw:
        return ContextSnapshot()

    raw_filters = raw.get("filters")
    filters: dict[str, str] = {}
    if isinstance(raw_filters, Mapping):
        for k, v in raw_filters.items():
            key = str(k).strip().lower()
            val = str(v).strip()
            if key in ALLOWED_FILTER_KEYS and val:
                filters[key] = val

    raw_page = raw.get("page", 1)
    try:
        page = max(1, int(raw_page))
    except (TypeError, ValueError):
        page = 1

    return ContextSnapshot(
        category=_optional_str(raw, "category"),
        filters=filters,
        product_sku=_optional_str(raw, "product_sku"),
        variant=_optional_str(raw, "variant"),
        order_id=_optional_str(raw, "order_id"),
        page=page,
        last_query=_optional_str(raw, "last_query"),
    )


def set_filter(snapshot: ContextSnapshot, key: str, value: str) -> ContextSnapshot:
    norm_key = key.strip().lower()
    norm_val = value.strip()
    if norm_key not in ALLOWED_FILTER_KEYS or not norm_val:
        return snapshot
    updated = dict(snapshot.filters)
    updated[norm_key] = norm_val
    return ContextSnapshot(
        category=snapshot.category,
        filters=updated,
        product_sku=snapshot.product_sku,
        variant=snapshot.variant,
        order_id=snapshot.order_id,
        page=1,
        last_query=snapshot.last_query,
    )


def clear_filter(snapshot: ContextSnapshot, key: str) -> ContextSnapshot:
    norm_key = key.strip().lower()
    if norm_key == "all":
        updated: dict[str, str] = {}
    else:
        updated = {k: v for k, v in snapshot.filters.items() if k != norm_key}
    return ContextSnapshot(
        category=snapshot.category,
        filters=updated,
        product_sku=snapshot.product_sku,
        variant=snapshot.variant,
        order_id=snapshot.order_id,
        page=1,
        last_query=snapshot.last_query,
    )
