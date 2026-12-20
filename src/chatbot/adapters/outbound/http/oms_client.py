from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

from chatbot.adapters.outbound.http.base_client import ResilientHttpClient
from chatbot.domain.order import Order, OrderSummary


def _optional_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _parse_datetime(value: Any) -> datetime | None:
    if isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.strip())
            return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
        except ValueError:
            return None
    return None


class HttpOmsClient:
    def __init__(self, http: ResilientHttpClient) -> None:
        self._http = http

    async def list_recent_orders(self, owner_id: str, limit: int = 3) -> Sequence[OrderSummary]:
        cleaned_owner = owner_id.strip()
        if not cleaned_owner:
            return []

        capped_limit = max(1, min(limit, 6))
        data = await self._http.request_json(
            "GET",
            "/orders",
            params={"owner_id": cleaned_owner, "limit": capped_limit},
        )
        if not isinstance(data, Mapping):
            return []

        raw_orders = data.get("orders")
        if not isinstance(raw_orders, list):
            return []

        summaries: list[OrderSummary] = []
        for item in raw_orders:
            if not isinstance(item, Mapping):
                continue
            item_owner = _optional_str(item.get("owner_id"))
            if item_owner is not None and item_owner != cleaned_owner:
                continue
            order_id = _optional_str(item.get("order_id"))
            status = _optional_str(item.get("status"))
            if not order_id or not status:
                continue
            summaries.append(
                OrderSummary(
                    order_id=order_id,
                    status=status,
                    created_at=_parse_datetime(item.get("created_at")),
                )
            )
            if len(summaries) >= capped_limit:
                break
        return summaries

    async def get_order_for_owner(self, order_id: str, owner_id: str) -> Order | None:
        cleaned_order_id = order_id.strip()
        cleaned_owner = owner_id.strip()
        if not cleaned_order_id or not cleaned_owner:
            return None

        safe_order_id = quote(cleaned_order_id, safe="")
        data = await self._http.request_json(
            "GET",
            f"/orders/{safe_order_id}",
            params={"owner_id": cleaned_owner},
        )
        if not isinstance(data, Mapping):
            return None

        returned_order_id = _optional_str(data.get("order_id"))
        returned_owner = _optional_str(data.get("owner_id"))
        status = _optional_str(data.get("status"))
        if not returned_order_id or not status:
            return None
        if returned_order_id != cleaned_order_id:
            return None

        if cleaned_owner.startswith("guest:"):
            guest_order_id = cleaned_owner.removeprefix("guest:")
            if guest_order_id != cleaned_order_id:
                return None
        elif returned_owner is not None and returned_owner != cleaned_owner:
            return None

        return Order(
            order_id=returned_order_id,
            owner_id=returned_owner or cleaned_owner,
            status=status,
            tracking_number=_optional_str(data.get("tracking_number")),
            created_at=_parse_datetime(data.get("created_at")),
        )
