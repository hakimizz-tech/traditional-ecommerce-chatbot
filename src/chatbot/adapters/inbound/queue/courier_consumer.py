from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from chatbot.application.services.courier_sync_service import CourierSyncService


class CourierEventConsumer:
    def __init__(self, courier_sync_service: CourierSyncService) -> None:
        self._courier_sync_service = courier_sync_service

    async def handle_message(self, raw_message: Mapping[str, Any]) -> bool:
        body = raw_message.get("Body", "{}")
        envelope = json.loads(body) if isinstance(body, str) else dict(body)

        event_id = str(envelope.get("event_id", "")).strip()
        provider = str(envelope.get("provider", "unknown")).strip()
        payload = envelope.get("body")
        if not event_id or not isinstance(payload, Mapping):
            return False

        await self._courier_sync_service.ingest_webhook(
            event_id=event_id,
            provider=provider,
            payload=payload,
        )
        return True
