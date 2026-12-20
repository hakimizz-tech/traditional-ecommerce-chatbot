from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any

from chatbot.application.ports.clock import Clock
from chatbot.application.ports.courier import CourierPort
from chatbot.application.ports.metrics import MetricsPort
from chatbot.application.ports.webhook_event_repo import WebhookEventRepository
from chatbot.domain.shipment import Shipment


class CourierSyncService:
    def __init__(
        self,
        courier: CourierPort,
        webhook_repo: WebhookEventRepository,
        clock: Clock,
        metrics: MetricsPort | None = None,
    ) -> None:
        self._courier = courier
        self._webhook_repo = webhook_repo
        self._clock = clock
        self._metrics = metrics

    async def ingest_webhook(
        self,
        event_id: str,
        provider: str,
        payload: Mapping[str, Any],
    ) -> Shipment | None:
        raw_bytes = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        body_hash = hashlib.sha256(raw_bytes).hexdigest()
        inserted = await self._webhook_repo.record(
            event_id=event_id,
            provider=provider,
            body_hash=body_hash,
            received_at=self._clock.now(),
        )
        if not inserted:
            if self._metrics:
                self._metrics.increment("courier.webhook_duplicate", tags={"provider": provider})
            return None

        shipment = await self._courier.parse_webhook_event(payload)
        await self._webhook_repo.mark_processed(event_id=event_id, processed_at=self._clock.now())
        if self._metrics:
            self._metrics.increment("courier.webhook_processed", tags={"provider": provider})
        return shipment

    async def reconcile_tracking(self, tracking_number: str) -> Shipment | None:
        shipment = await self._courier.poll_shipment(tracking_number)
        if self._metrics and shipment is not None:
            self._metrics.increment("courier.reconciled", tags={"status": shipment.status.value})
        return shipment
