from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

from chatbot.adapters.outbound.http.base_client import ResilientHttpClient
from chatbot.domain.product import Variant
from chatbot.domain.stock import StockStatus, band_from_available


def _optional_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _parse_datetime(value: Any) -> datetime:
    if isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.strip())
            return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
        except ValueError:
            pass
    return datetime.now(UTC)


class HttpInventoryClient:
    def __init__(self, http: ResilientHttpClient, low_stock_threshold: int = 5) -> None:
        self._http = http
        self._low_stock_threshold = low_stock_threshold

    async def get_variant_stock(
        self,
        sku: str,
        variant: str | None = None,
        location: str | None = None,
    ) -> tuple[Variant, StockStatus] | None:
        cleaned_sku = sku.strip()
        if not cleaned_sku:
            return None

        params: dict[str, str] = {}
        if variant and variant.strip():
            params["variant"] = variant.strip()
        if location and location.strip():
            params["location"] = location.strip()

        safe_sku = quote(cleaned_sku, safe="")
        data = await self._http.request_json(
            "GET",
            f"/stock/{safe_sku}",
            params=params or None,
        )
        if not isinstance(data, Mapping):
            return None

        resolved_sku = _optional_str(data.get("sku")) or cleaned_sku
        resolved_variant = (
            _optional_str(data.get("variant"))
            or _optional_str(data.get("variant_id"))
            or _optional_str(variant)
            or "default"
        )
        raw_available = data.get("available", 0)
        try:
            available_qty = int(raw_available)
        except (TypeError, ValueError):
            available_qty = 0

        band = band_from_available(
            available=available_qty,
            low_stock_threshold=self._low_stock_threshold,
        )
        as_of = _parse_datetime(data.get("as_of"))
        return (
            Variant(
                sku=resolved_sku,
                variant_id=resolved_variant,
                size=_optional_str(data.get("size")),
                colour=_optional_str(data.get("colour") or data.get("color")),
            ),
            StockStatus(band=band, as_of=as_of),
        )
