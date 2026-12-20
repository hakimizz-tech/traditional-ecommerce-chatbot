from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Category:
    category_id: str
    name: str
    parent_id: str | None = None


@dataclass(frozen=True, slots=True)
class Variant:
    sku: str
    variant_id: str
    size: str | None = None
    colour: str | None = None


@dataclass(frozen=True, slots=True)
class Product:
    sku: str
    name: str
    category: str
    brand: str | None = None
    price: float | None = None
    currency: str = "KES"
    variants: tuple[Variant, ...] = ()


@dataclass(frozen=True, slots=True)
class FilterSet:
    category: str | None = None
    brand: str | None = None
    price_range: str | None = None
    size: str | None = None
    colour: str | None = None
    sort_by: str | None = None
    page: int = 1
    page_size: int = 10
