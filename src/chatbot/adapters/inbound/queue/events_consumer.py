from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from chatbot.application.ports.metrics import MetricsPort
from chatbot.application.ports.notification import NotificationPort
from chatbot.application.ports.restock_repo import RestockRepository
from chatbot.observability.logging import get_logger

_logger = get_logger("chatbot.events_consumer")

_ANALYTICS_EVENTS = frozenset(
    {
        "chat_opened",
        "node_viewed",
        "button_clicked",
        "filter_applied",
        "stock_checked",
        "tracking_viewed",
        "fallback_triggered",
        "handoff_started",
        "csat_submitted",
    }
)

_SAFE_LOG_KEYS = (
    "session_id",
    "node_id",
    "flow_version",
    "is_fallback",
    "band",
    "status",
    "reason",
    "rating",
    "authenticated",
)


class EventsConsumer:
    def __init__(
        self,
        notification_port: NotificationPort | None = None,
        restock_repo: RestockRepository | None = None,
        metrics: MetricsPort | None = None,
    ) -> None:
        self._notification_port = notification_port
        self._restock_repo = restock_repo
        self._metrics = metrics

    async def handle_message(self, raw_message: Mapping[str, Any]) -> bool:
        body = raw_message.get("Body", "{}")
        try:
            envelope = json.loads(body) if isinstance(body, str) else dict(body)
        except json.JSONDecodeError:
            _logger.warning("events.invalid_json")
            return False

        if not isinstance(envelope, Mapping):
            return False

        event_type = str(envelope.get("event_type", "")).strip()
        if not event_type:
            return False

        raw_payload = envelope.get("payload")
        payload: Mapping[str, Any] = raw_payload if isinstance(raw_payload, Mapping) else envelope

        if event_type in {"restock_alert", "restock.due"}:
            return await self._handle_restock_alert(payload)

        if event_type in {"delivery_update", "shipment.updated"}:
            return await self._handle_delivery_update(payload)

        if event_type in _ANALYTICS_EVENTS:
            return self._handle_analytics_event(event_type, payload)

        _logger.warning("events.unknown_type", extra={"fields": {"event_type": event_type}})
        if self._metrics:
            self._metrics.increment("events.unknown", tags={"event_type": event_type})
        return True

    async def _handle_restock_alert(self, payload: Mapping[str, Any]) -> bool:
        user_id = str(payload.get("user_id", "")).strip()
        sku = str(payload.get("sku", "")).strip()
        if not user_id or not sku or self._notification_port is None:
            return False

        raw_variant = payload.get("variant")
        variant = str(raw_variant).strip() if raw_variant is not None and str(raw_variant).strip() else None
        channel = str(payload.get("channel", "widget")).strip() or "widget"
        sub_id = str(payload.get("sub_id", "")).strip()

        sent = await self._notification_port.send_restock_alert(
            user_id=user_id,
            sku=sku,
            variant=variant,
            channel=channel,
        )
        if not sent:
            if self._metrics:
                self._metrics.increment("events.restock_failed")
            return False

        if sub_id and self._restock_repo is not None:
            await self._restock_repo.mark_notified(sub_id)
        if self._metrics:
            self._metrics.increment("events.restock_sent", tags={"channel": channel})
        return True

    async def _handle_delivery_update(self, payload: Mapping[str, Any]) -> bool:
        user_id = str(payload.get("user_id", "")).strip()
        order_id = str(payload.get("order_id", "")).strip()
        delivery_status = str(payload.get("status", "")).strip()
        if not user_id or not order_id or not delivery_status or self._notification_port is None:
            return False

        channel = str(payload.get("channel", "widget")).strip() or "widget"
        sent = await self._notification_port.send_delivery_update(
            user_id=user_id,
            order_id=order_id,
            status=delivery_status,
            channel=channel,
        )
        if self._metrics:
            metric = "events.delivery_update_sent" if sent else "events.delivery_update_failed"
            self._metrics.increment(metric, tags={"channel": channel})
        return sent

    def _handle_analytics_event(self, event_type: str, payload: Mapping[str, Any]) -> bool:
        fields: dict[str, Any] = {"event_type": event_type}
        for key in _SAFE_LOG_KEYS:
            if key in payload:
                fields[key] = payload[key]
        _logger.info("domain.event", extra={"fields": fields})
        if self._metrics:
            self._metrics.increment("events.forwarded", tags={"event_type": event_type})
        return True
