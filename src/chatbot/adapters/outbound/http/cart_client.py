from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from chatbot.adapters.outbound.http.base_client import ResilientHttpClient
from chatbot.application.ports.cart import CartAddResult


def _safe_url(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if text and text.startswith(("https://", "http://")):
        return text
    return None


class HttpCartClient:
    def __init__(self, http: ResilientHttpClient) -> None:
        self._http = http

    async def add_item(
        self,
        user_id: str | None,
        sku: str,
        variant: str | None = None,
        quantity: int = 1,
    ) -> CartAddResult:
        cleaned_sku = sku.strip()
        if not cleaned_sku:
            return CartAddResult(added=False)

        payload: dict[str, Any] = {
            "sku": cleaned_sku,
            "quantity": max(1, quantity),
        }
        if variant and variant.strip():
            payload["variant"] = variant.strip()

        headers = {"X-User-Id": user_id.strip()} if user_id and user_id.strip() else None
        data = await self._http.request_json(
            "POST",
            "/cart/items",
            json_body=payload,
            headers=headers,
            allow_not_found=False,
            allow_retry=False,
        )
        if not isinstance(data, Mapping):
            return CartAddResult(added=False)
        return CartAddResult(
            added=bool(data.get("added", True)),
            deep_link=_safe_url(data.get("deep_link")),
        )
