from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Mapping
from typing import Any

from chatbot.application.ports.metrics import MetricsPort
from chatbot.application.ports.notification import NotificationPort
from chatbot.application.ports.restock_repo import RestockRepository
from chatbot.observability.logging import get_logger
from chatbot.observability.tracing import (
    clear_trace_context,
    get_correlation_id,
    set_trace_context,
)

_logger = get_logger("chatbot.events_consumer")

_MAX_SQS_BYTES = 262_144
_MAX_FIELD_LEN = 128
_MAX_STATUS_LEN = 64
_MAX_LOG_STR_LEN = 128

_SINGLE_LINE_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_SAFE_EVENT_TYPE_RE = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9._\-]{0,63}\Z")
_SAFE_CHANNEL_RE = re.compile(r"\A[a-z0-9][a-z0-9_\-]{0,31}\Z")
_SAFE_REQUEST_ID_RE = re.compile(r"\A[A-Za-z0-9._\-]{1,128}\Z")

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


def _reject_non_standard_constant(value: str) -> Any:
    raise ValueError(f"Invalid JSON constant: {value}")


def _user_ref(user_id: str) -> str:
    return hashlib.sha256(user_id.encode("utf-8")).hexdigest()[:12]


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


def _clean_required_str(
    payload: Mapping[str, Any],
    key: str,
    max_len: int = _MAX_FIELD_LEN,
) -> str | None:
    raw = payload.get(key)
    if not isinstance(raw, str) or _SINGLE_LINE_CTRL_RE.search(raw):
        return None
    cleaned = raw.strip()
    if not cleaned or len(cleaned) > max_len:
        return None
    return cleaned


def _clean_optional_str(
    payload: Mapping[str, Any],
    key: str,
    max_len: int = _MAX_FIELD_LEN,
) -> tuple[bool, str | None]:
    if key not in payload:
        return True, None
    raw = payload[key]
    if raw is None:
        return True, None
    if not isinstance(raw, str) or _SINGLE_LINE_CTRL_RE.search(raw):
        return False, None
    cleaned = raw.strip()
    if len(cleaned) > max_len:
        return False, None
    return True, cleaned or None


def _clean_channel(payload: Mapping[str, Any], default: str = "widget") -> str | None:
    raw = payload.get("channel")
    if raw is None:
        return default
    if not isinstance(raw, str) or _SINGLE_LINE_CTRL_RE.search(raw):
        return None
    cleaned = raw.strip().lower()
    if not cleaned:
        return default
    if not _SAFE_CHANNEL_RE.fullmatch(cleaned):
        return None
    return cleaned


def _sanitize_log_value(value: Any) -> str | int | float | bool | None:
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, str):
        cleaned = _SINGLE_LINE_CTRL_RE.sub(" ", value).strip()
        return cleaned[:_MAX_LOG_STR_LEN]
    return None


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
                _logger.warning(
                    "events.invalid_message",
                    extra={"fields": {"reason": error_reason, "message_id": message_id}},
                )
                return False

            raw_event_type = envelope.get("event_type")
            if not isinstance(raw_event_type, str) or _SINGLE_LINE_CTRL_RE.search(raw_event_type):
                _logger.warning(
                    "events.invalid_message",
                    extra={"fields": {"reason": "invalid_event_type", "message_id": message_id}},
                )
                return False
            event_type = raw_event_type.strip()
            if not _SAFE_EVENT_TYPE_RE.fullmatch(event_type):
                _logger.warning(
                    "events.invalid_message",
                    extra={"fields": {"reason": "invalid_event_type", "message_id": message_id}},
                )
                return False

            if "payload" in envelope:
                raw_payload = envelope["payload"]
                if not isinstance(raw_payload, Mapping):
                    _logger.warning(
                        "events.invalid_payload",
                        extra={
                            "fields": {
                                "event_type": event_type,
                                "reason": "payload_not_object",
                                "message_id": message_id,
                            }
                        },
                    )
                    return False
                payload: Mapping[str, Any] = raw_payload
            else:
                payload = envelope

            if event_type in {"restock_alert", "restock.due"}:
                return await self._handle_restock_alert(event_type, payload, message_id)

            if event_type in {"delivery_update", "shipment.updated"}:
                return await self._handle_delivery_update(event_type, payload, message_id)

            if event_type in _ANALYTICS_EVENTS:
                return self._handle_analytics_event(event_type, payload, message_id)

            _logger.warning(
                "events.unknown_type",
                extra={"fields": {"event_type": event_type, "message_id": message_id}},
            )
            if self._metrics:
                self._metrics.increment("events.unknown", tags={"event_type": "unknown"})
            return True
        finally:
            if correlation_id:
                if previous_cid:
                    set_trace_context(correlation_id=previous_cid)
                else:
                    clear_trace_context()

    async def _handle_restock_alert(
        self,
        event_type: str,
        payload: Mapping[str, Any],
        message_id: str,
    ) -> bool:
        if self._notification_port is None:
            _logger.warning(
                "events.missing_dependency",
                extra={
                    "fields": {
                        "event_type": event_type,
                        "dependency": "notification_port",
                        "message_id": message_id,
                    }
                },
            )
            return False

        user_id = _clean_required_str(payload, "user_id")
        sku = _clean_required_str(payload, "sku")
        variant_ok, variant = _clean_optional_str(payload, "variant")
        sub_id_ok, sub_id = _clean_optional_str(payload, "sub_id")
        channel = _clean_channel(payload)
        if not user_id or not sku or not variant_ok or not sub_id_ok or channel is None:
            _logger.warning(
                "events.invalid_payload",
                extra={
                    "fields": {
                        "event_type": event_type,
                        "reason": "invalid_restock_fields",
                        "message_id": message_id,
                    }
                },
            )
            return False

        sent = await self._notification_port.send_restock_alert(
            user_id=user_id,
            sku=sku,
            variant=variant,
            channel=channel,
        )
        if not sent:
            _logger.warning(
                "events.restock_failed",
                extra={
                    "fields": {
                        "user_ref": _user_ref(user_id),
                        "channel": channel,
                        "message_id": message_id,
                    }
                },
            )
            if self._metrics:
                self._metrics.increment("events.restock_failed")
            return False

        if sub_id and self._restock_repo is not None:
            try:
                await self._restock_repo.mark_notified(sub_id)
            except Exception as exc:
                _logger.error(
                    "events.restock_mark_notified_failed",
                    extra={
                        "fields": {
                            "sub_id": sub_id,
                            "message_id": message_id,
                            "error_type": type(exc).__name__,
                        }
                    },
                )
                raise

        if self._metrics:
            self._metrics.increment("events.restock_sent", tags={"channel": channel})
        return True

    async def _handle_delivery_update(
        self,
        event_type: str,
        payload: Mapping[str, Any],
        message_id: str,
    ) -> bool:
        if self._notification_port is None:
            _logger.warning(
                "events.missing_dependency",
                extra={
                    "fields": {
                        "event_type": event_type,
                        "dependency": "notification_port",
                        "message_id": message_id,
                    }
                },
            )
            return False

        user_id = _clean_required_str(payload, "user_id")
        order_id = _clean_required_str(payload, "order_id")
        delivery_status = _clean_required_str(payload, "status", max_len=_MAX_STATUS_LEN)
        channel = _clean_channel(payload)
        if not user_id or not order_id or not delivery_status or channel is None:
            _logger.warning(
                "events.invalid_payload",
                extra={
                    "fields": {
                        "event_type": event_type,
                        "reason": "invalid_delivery_fields",
                        "message_id": message_id,
                    }
                },
            )
            return False

        sent = await self._notification_port.send_delivery_update(
            user_id=user_id,
            order_id=order_id,
            status=delivery_status,
            channel=channel,
        )
        if self._metrics:
            metric = "events.delivery_update_sent" if sent else "events.delivery_update_failed"
            self._metrics.increment(metric, tags={"channel": channel})
        if not sent:
            _logger.warning(
                "events.delivery_update_failed",
                extra={
                    "fields": {
                        "user_ref": _user_ref(user_id),
                        "channel": channel,
                        "message_id": message_id,
                    }
                },
            )
        return sent

    def _handle_analytics_event(
        self,
        event_type: str,
        payload: Mapping[str, Any],
        message_id: str,
    ) -> bool:
        fields: dict[str, Any] = {"event_type": event_type}
        if message_id:
            fields["message_id"] = message_id
        for key in _SAFE_LOG_KEYS:
            if key in payload:
                sanitized = _sanitize_log_value(payload[key])
                if sanitized is not None:
                    fields[key] = sanitized
        _logger.info("domain.event", extra={"fields": fields})
        if self._metrics:
            self._metrics.increment("events.forwarded", tags={"event_type": event_type})
        return True
