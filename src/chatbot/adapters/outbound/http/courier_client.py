from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

from chatbot.adapters.outbound.http.base_client import ResilientHttpClient
from chatbot.domain.shipment import Shipment, ShipmentStatus

_STATUS_MAP: dict[str, ShipmentStatus] = {
    "processing": ShipmentStatus.PROCESSING,
    "pending": ShipmentStatus.PROCESSING,
    "shipped": ShipmentStatus.SHIPPED,
    "in_transit": ShipmentStatus.SHIPPED,
    "out_for_delivery": ShipmentStatus.OUT_FOR_DELIVERY,
    "delivered": ShipmentStatus.DELIVERED,
    "exception": ShipmentStatus.EXCEPTION,
    "delayed": ShipmentStatus.EXCEPTION,
    "failed_delivery": ShipmentStatus.EXCEPTION,
}


def _optional_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _safe_url(value: Any) -> str | None:
    text = _optional_str(value)
    if text and text.startswith(("https://", "http://")):
        return text
    return None


def _parse_datetime(value: Any) -> datetime | None:
    if isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.strip())
            return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
        except ValueError:
            return None
    return None


def _map_status(raw_status: Any) -> ShipmentStatus:
    text = _optional_str(raw_status)
    if not text:
        return ShipmentStatus.UNKNOWN
    return _STATUS_MAP.get(text.lower(), ShipmentStatus.UNKNOWN)


def _parse_shipment(
    raw: Mapping[str, Any],
    fallback_order_id: str = "",
    fallback_tracking_number: str = "",
) -> Shipment | None:
    order_id = _optional_str(raw.get("order_id")) or fallback_order_id
    tracking_number = _optional_str(raw.get("tracking_number")) or fallback_tracking_number
    if not order_id or not tracking_number:
        return None

    return Shipment(
        order_id=order_id,
        tracking_number=tracking_number,
        courier=_optional_str(raw.get("courier")) or "unknown",
        status=_map_status(raw.get("status")),
        eta=_optional_str(raw.get("eta")),
        tracking_url=_safe_url(raw.get("tracking_url")),
        updated_at=_parse_datetime(raw.get("updated_at")),
    )


class HttpCourierClient:
    def __init__(self, http: ResilientHttpClient) -> None:
        self._http = http

    async def get_shipment(self, order_id: str, owner_id: str | None = None) -> Shipment | None:
        cleaned_order_id = order_id.strip()
        if not cleaned_order_id:
            return None

        params = {"owner_id": owner_id.strip()} if owner_id and owner_id.strip() else None
        safe_order_id = quote(cleaned_order_id, safe="")
        data = await self._http.request_json(
            "GET",
            f"/orders/{safe_order_id}/shipment",
            params=params,
        )
        if not isinstance(data, Mapping):
            return None
        return _parse_shipment(data, fallback_order_id=cleaned_order_id)

    async def parse_webhook_event(self, payload: Mapping[str, Any]) -> Shipment | None:
        nested = payload.get("body")
        source: Mapping[str, Any] = nested if isinstance(nested, Mapping) else payload
        return _parse_shipment(source)

    async def poll_shipment(self, tracking_number: str) -> Shipment | None:
        cleaned_tracking = tracking_number.strip()
        if not cleaned_tracking:
            return None

        safe_tracking = quote(cleaned_tracking, safe="")
        data = await self._http.request_json(
            "GET",
            f"/shipments/{safe_tracking}",
        )
        if not isinstance(data, Mapping):
            return None
        return _parse_shipment(data, fallback_tracking_number=cleaned_tracking)
