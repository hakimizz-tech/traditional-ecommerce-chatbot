from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any, Protocol

from chatbot.application.ports.metrics import MetricsPort
from chatbot.observability.logging import get_logger
from chatbot.observability.tracing import (
    clear_trace_context,
    get_correlation_id,
    set_trace_context,
)

_logger = get_logger("chatbot.courier_consumer")

_MAX_SQS_BYTES = 262_144
_SINGLE_LINE_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_SAFE_EVENT_ID_RE = re.compile(r"\A[A-Za-z0-9._\-:]{1,128}\Z")
_SAFE_PROVIDER_RE = re.compile(r"\A[a-z0-9][a-z0-9_\-]{0,63}\Z")
_SAFE_REQUEST_ID_RE = re.compile(r"\A[A-Za-z0-9._\-]{1,128}\Z")


class CourierWebhookIngestor(Protocol):
    async def ingest_webhook(
        self,
        event_id: str,
        provider: str,
        payload: Mapping[str, Any],
    ) -> Any: ...


def _reject_non_standard_constant(value: str) -> Any:
    raise ValueError(f"Invalid JSON constant: {value}")


def _safe_message_id(raw_message: Any) -> str:
    if not isinstance(raw_message, Mapping):
        return ""
    raw = raw_message.get("MessageId")
    if not isinstance(raw, str) or _SINGLE_LINE_CTRL_RE.search(raw):
        return ""
    cleaned = raw.strip()
    return cleaned if _SAFE_REQUEST_ID_RE.fullmatch(cleaned) else ""


def _extract_correlation_id(raw_message: Mapping[str, Any]) -> str:
    attrs = raw_message.get("MessageAttributes")
    if not isinstance(attrs, Mapping):
        return ""
    entry = attrs.get("X-Request-ID")
    if not isinstance(entry, Mapping):
        return ""
    value = entry.get("StringValue")
    if not isinstance(value, str) or _SINGLE_LINE_CTRL_RE.search(value):
        return ""
    cleaned = value.strip(" \t")
    return cleaned if _SAFE_REQUEST_ID_RE.fullmatch(cleaned) else ""


def _parse_envelope(raw_message: Any) -> tuple[dict[str, Any] | None, str]:
    if not isinstance(raw_message, Mapping):
        return None, "invalid_message"
    if "Body" not in raw_message:
        return None, "missing_body"
    body = raw_message["Body"]
    if isinstance(body, Mapping):
        return dict(body), ""
    if isinstance(body, (bytes, bytearray)):
        if len(body) > _MAX_SQS_BYTES:
            return None, "body_too_large"
        try:
            decoded = body.decode("utf-8")
        except UnicodeDecodeError:
            return None, "invalid_utf8"
    elif isinstance(body, str):
        if len(body) > _MAX_SQS_BYTES or len(body.encode("utf-8")) > _MAX_SQS_BYTES:
            return None, "body_too_large"
        decoded = body
    else:
        return None, "invalid_body_type"

    try:
        parsed = json.loads(decoded, parse_constant=_reject_non_standard_constant)
    except (json.JSONDecodeError, ValueError):
        return None, "invalid_json"
    if not isinstance(parsed, dict):
        return None, "envelope_not_object"
    return parsed, ""


def _extract_event_id(envelope: Mapping[str, Any]) -> str | None:
    raw = envelope.get("event_id")
    if not isinstance(raw, str) or _SINGLE_LINE_CTRL_RE.search(raw):
        return None
    cleaned = raw.strip()
    if not _SAFE_EVENT_ID_RE.fullmatch(cleaned):
        return None
    return cleaned


def _extract_provider(envelope: Mapping[str, Any]) -> str | None:
    if "provider" not in envelope:
        return "unknown"
    raw = envelope["provider"]
    if not isinstance(raw, str) or _SINGLE_LINE_CTRL_RE.search(raw):
        return None
    cleaned = raw.strip().lower()
    if not cleaned:
        return "unknown"
    if not _SAFE_PROVIDER_RE.fullmatch(cleaned):
        return None
    return cleaned


class CourierEventConsumer:
    def __init__(
        self,
        courier_sync_service: CourierWebhookIngestor,
        metrics: MetricsPort | None = None,
    ) -> None:
        self._courier_sync_service = courier_sync_service
        self._metrics = metrics

    async def handle_message(self, raw_message: Mapping[str, Any]) -> bool:
        message_id = _safe_message_id(raw_message)
        correlation_id = (
            _extract_correlation_id(raw_message) if isinstance(raw_message, Mapping) else ""
        )
        previous_cid = get_correlation_id()
        if correlation_id:
            set_trace_context(correlation_id=correlation_id)

        try:
            envelope, error_reason = _parse_envelope(raw_message)
            if envelope is None:
                self._record_invalid(reason=error_reason, message_id=message_id)
                return False

            event_id = _extract_event_id(envelope)
            if event_id is None:
                self._record_invalid(reason="invalid_event_id", message_id=message_id)
                return False

            provider = _extract_provider(envelope)
            if provider is None:
                self._record_invalid(
                    reason="invalid_provider",
                    message_id=message_id,
                    event_id=event_id,
                )
                return False

            payload = envelope.get("body")
            if not isinstance(payload, Mapping):
                self._record_invalid(
                    reason="invalid_body_payload",
                    message_id=message_id,
                    event_id=event_id,
                )
                return False

            try:
                await self._courier_sync_service.ingest_webhook(
                    event_id=event_id,
                    provider=provider,
                    payload=payload,
                )
            except Exception as exc:
                _logger.error(
                    "courier.ingest_failed",
                    extra={
                        "fields": {
                            "event_id": event_id,
                            "provider": provider,
                            "message_id": message_id,
                            "error_type": type(exc).__name__,
                        }
                    },
                )
                if self._metrics:
                    self._metrics.increment("courier.failed", tags={"provider": provider})
                raise

            _logger.info(
                "courier.ingested",
                extra={
                    "fields": {
                        "event_id": event_id,
                        "provider": provider,
                        "message_id": message_id,
                    }
                },
            )
            if self._metrics:
                self._metrics.increment("courier.ingested", tags={"provider": provider})
            return True
        finally:
            if correlation_id:
                if previous_cid:
                    set_trace_context(correlation_id=previous_cid)
                else:
                    clear_trace_context()

    def _record_invalid(
        self,
        reason: str,
        message_id: str,
        event_id: str = "",
    ) -> None:
        fields: dict[str, Any] = {"reason": reason}
        if message_id:
            fields["message_id"] = message_id
        if event_id:
            fields["event_id"] = event_id
        _logger.warning("courier.invalid_message", extra={"fields": fields})
        if self._metrics:
            self._metrics.increment("courier.invalid", tags={"reason": reason})
