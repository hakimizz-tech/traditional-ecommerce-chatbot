from __future__ import annotations

import json
import logging
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from chatbot.observability.tracing import get_correlation_id, get_session_id
from chatbot.security.pii import redact_text

_REDACTED_KEYS = frozenset(
    {
        "authorization",
        "cookie",
        "otp",
        "password",
        "phone",
        "email",
        "token",
        "action_token",
        "secret",
        "signature",
        "raw_body",
    }
)


def _sanitize_value(key: str, value: Any) -> Any:
    if key.lower() in _REDACTED_KEYS:
        return "[REDACTED]"
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, Mapping):
        return {str(k): _sanitize_value(str(k), v) for k, v in value.items()}
    return value


class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_text(record.getMessage()),
        }
        cid = get_correlation_id()
        if cid:
            payload["correlation_id"] = cid
        sid = get_session_id()
        if sid:
            payload["session_id"] = sid

        extra = getattr(record, "fields", None)
        if isinstance(extra, Mapping):
            for k, v in extra.items():
                payload[str(k)] = _sanitize_value(str(k), v)

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        return json.dumps(payload, default=str, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    root.setLevel(level.upper())
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonLogFormatter())
    root.handlers.clear()
    root.addHandler(handler)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
