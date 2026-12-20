from __future__ import annotations

import asyncio
import hashlib
import json
import os
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from chatbot.domain.errors import IntegrationUnavailable
from chatbot.observability.logging import get_logger
from chatbot.observability.tracing import get_correlation_id

_logger = get_logger("chatbot.outbound.sqs")
_MAX_SQS_BYTES = 262_144


def _derive_endpoint_url(queue_url: str, explicit_endpoint: str | None) -> str | None:
    if explicit_endpoint and explicit_endpoint.strip():
        return explicit_endpoint.strip()
    parts = urlsplit(queue_url)
    host = (parts.hostname or "").lower()
    if parts.scheme and parts.netloc and host and not host.endswith(".amazonaws.com"):
        return f"{parts.scheme}://{parts.netloc}"
    return None


def _build_message_attributes(extra: Mapping[str, str]) -> dict[str, dict[str, str]]:
    attrs: dict[str, dict[str, str]] = {}
    cid = get_correlation_id()
    if cid:
        attrs["X-Request-ID"] = {"DataType": "String", "StringValue": cid}
    for key, value in extra.items():
        cleaned = value.strip()
        if cleaned:
            attrs[key] = {"DataType": "String", "StringValue": cleaned}
    return attrs


class SqsEventPublisher:
    def __init__(
        self,
        courier_queue_url: str,
        events_queue_url: str,
        region_name: str = "af-south-1",
        endpoint_url: str | None = None,
        sqs_client: Any | None = None,
    ) -> None:
        self._courier_queue_url = courier_queue_url.strip()
        self._events_queue_url = events_queue_url.strip()
        self._region_name = region_name.strip() or "af-south-1"
        self._explicit_endpoint_url = endpoint_url
        self._injected_client = sqs_client
        self._clients: dict[str | None, Any] = {}

    def _get_client(self, queue_url: str) -> Any:
        if self._injected_client is not None:
            return self._injected_client
        resolved_endpoint = _derive_endpoint_url(queue_url, self._explicit_endpoint_url)
        client = self._clients.get(resolved_endpoint)
        if client is None:
            client_kwargs: dict[str, Any] = {
                "region_name": self._region_name,
                "endpoint_url": resolved_endpoint,
            }
            if resolved_endpoint is not None:
                client_kwargs["aws_access_key_id"] = os.getenv("AWS_ACCESS_KEY_ID") or "test"
                client_kwargs["aws_secret_access_key"] = (
                    os.getenv("AWS_SECRET_ACCESS_KEY") or "test"
                )
            client = boto3.client("sqs", **client_kwargs)
            self._clients[resolved_endpoint] = client
        return client

    async def _send(
        self,
        queue_url: str,
        envelope: Mapping[str, Any],
        attributes: Mapping[str, str],
        fifo_group_id: str,
        deduplication_id: str,
    ) -> None:
        if not queue_url:
            raise IntegrationUnavailable("SQS queue URL is not configured")

        body = json.dumps(envelope, separators=(",", ":"), default=str)
        if len(body.encode("utf-8")) > _MAX_SQS_BYTES:
            raise IntegrationUnavailable("SQS message payload exceeds 256 KiB limit")

        kwargs: dict[str, Any] = {
            "QueueUrl": queue_url,
            "MessageBody": body,
        }
        msg_attrs = _build_message_attributes(attributes)
        if msg_attrs:
            kwargs["MessageAttributes"] = msg_attrs

        if queue_url.endswith(".fifo"):
            kwargs["MessageGroupId"] = fifo_group_id
            kwargs["MessageDeduplicationId"] = deduplication_id

        client = self._get_client(queue_url)
        try:
            await asyncio.to_thread(client.send_message, **kwargs)
        except (BotoCoreError, ClientError, OSError) as exc:
            _logger.error(
                "sqs.send_failed",
                extra={"fields": {"error_type": type(exc).__name__, "group": fifo_group_id}},
            )
            raise IntegrationUnavailable("Failed to enqueue message to SQS") from exc

    async def publish_domain_event(self, event_type: str, payload: Mapping[str, Any]) -> None:
        cleaned_type = event_type.strip()
        if not cleaned_type:
            raise ValueError("event_type must not be empty")

        envelope: dict[str, Any] = {
            "event_type": cleaned_type,
            "payload": dict(payload),
        }
        digest = hashlib.sha256(
            json.dumps(envelope, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
        ).hexdigest()
        await self._send(
            queue_url=self._events_queue_url,
            envelope=envelope,
            attributes={"EventType": cleaned_type},
            fifo_group_id=cleaned_type,
            deduplication_id=digest[:80],
        )

    async def enqueue_courier_event(self, event_id: str, payload: Mapping[str, Any]) -> None:
        cleaned_event_id = event_id.strip()
        if not cleaned_event_id:
            raise ValueError("event_id must not be empty")

        if "provider" in payload and "body" in payload and isinstance(payload["body"], Mapping):
            provider = str(payload["provider"]).strip() or "unknown"
            event_body: dict[str, Any] = dict(payload["body"])
        else:
            provider = str(payload.get("provider", "unknown")).strip() or "unknown"
            event_body = dict(payload)

        envelope: dict[str, Any] = {
            "event_id": cleaned_event_id,
            "provider": provider,
            "body": event_body,
        }
        await self._send(
            queue_url=self._courier_queue_url,
            envelope=envelope,
            attributes={"Provider": provider, "EventId": cleaned_event_id},
            fifo_group_id=provider,
            deduplication_id=cleaned_event_id[:128],
        )
