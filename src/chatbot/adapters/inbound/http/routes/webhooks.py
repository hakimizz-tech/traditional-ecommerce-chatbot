from __future__ import annotations

import json
import re
from typing import Any, Protocol

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status

from chatbot.adapters.inbound.http.deps import get_event_publisher, get_settings
from chatbot.adapters.inbound.http.schemas.webhooks import WebhookAcceptedResponse
from chatbot.application.ports.event_publisher import EventPublisher
from chatbot.observability.logging import get_logger
from chatbot.security.webhook_hmac import WebhookVerificationError, verify_webhook_signature

router = APIRouter(prefix="/webhooks", tags=["webhooks"])

_logger = get_logger("chatbot.http.webhooks")

MAX_WEBHOOK_BODY_BYTES = 20_480
WEBHOOK_MAX_SKEW_SECONDS = 300
_SAFE_PROVIDER_RE = re.compile(r"\A[a-z0-9][a-z0-9_\-]{0,63}\Z")
_SAFE_EVENT_ID_RE = re.compile(r"\A[A-Za-z0-9._\-:]{1,128}\Z")


class WebhookSettings(Protocol):
    @property
    def webhook_hmac_secret_current(self) -> Any: ...

    @property
    def webhook_hmac_secret_previous(self) -> Any: ...


def _extract_secret(value: Any) -> str:
    if value is None:
        return ""
    getter = getattr(value, "get_secret_value", None)
    raw = getter() if callable(getter) else value
    return raw if isinstance(raw, str) else ""


def _normalize_provider(raw_provider: str, settings: Any) -> str:
    normalized = raw_provider.strip().lower()
    if not _SAFE_PROVIDER_RE.fullmatch(normalized):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid webhook provider",
        )
    allowed = getattr(settings, "allowed_webhook_providers", None)
    if isinstance(allowed, (set, frozenset, list, tuple)) and allowed:
        allowed_normalized = {str(item).strip().lower() for item in allowed if str(item).strip()}
        if allowed_normalized and normalized not in allowed_normalized:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Unknown webhook provider",
            )
    return normalized


def _validate_content_length(content_length: str) -> None:
    raw = content_length.strip(" \t")
    if not raw:
        return
    try:
        declared = int(raw)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid Content-Length header",
        ) from exc
    if declared < 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid Content-Length header",
        )
    if declared > MAX_WEBHOOK_BODY_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Webhook body exceeds allowed size",
        )


async def _read_bounded_body(request: Request, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        if not chunk:
            continue
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="Webhook body exceeds allowed size",
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _reject_non_standard_constant(value: str) -> Any:
    raise ValueError(f"Invalid JSON constant: {value}")


def _extract_body_event_id(raw_value: Any) -> str:
    if raw_value is None or isinstance(raw_value, bool):
        return ""
    if isinstance(raw_value, int):
        return str(raw_value)
    if isinstance(raw_value, str):
        return raw_value.strip()
    return ""


def _resolve_event_id(header_value: str, body_value: Any) -> str:
    header_id = header_value.strip(" \t")
    body_id = _extract_body_event_id(body_value)

    if header_id and not _SAFE_EVENT_ID_RE.fullmatch(header_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid X-Event-Id header",
        )
    if body_id and not _SAFE_EVENT_ID_RE.fullmatch(body_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid event_id in webhook payload",
        )
    if header_id and body_id and header_id != body_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Conflicting event_id in header and payload",
        )
    resolved = header_id or body_id
    if not resolved:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing event_id",
        )
    return resolved


@router.post(
    "/courier/{provider}",
    response_model=WebhookAcceptedResponse,
    status_code=status.HTTP_200_OK,
)
async def receive_courier_webhook(
    provider: str,
    request: Request,
    response: Response,
    settings: WebhookSettings = Depends(get_settings),
    publisher: EventPublisher | None = Depends(get_event_publisher),
    content_type: str = Header(default=""),
    content_length: str = Header(default="", alias="Content-Length"),
    x_signature: str = Header(default="", alias="X-Signature"),
    x_timestamp: str = Header(default="", alias="X-Timestamp"),
    x_event_id: str = Header(default="", alias="X-Event-Id"),
) -> WebhookAcceptedResponse:
    normalized_provider = _normalize_provider(provider, settings)

    media_type = content_type.split(";", 1)[0].strip().lower()
    if media_type != "application/json":
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Content-Type must be application/json",
        )

    _validate_content_length(content_length)
    raw_body = await _read_bounded_body(request, MAX_WEBHOOK_BODY_BYTES)

    try:
        verify_webhook_signature(
            raw_body=raw_body,
            signature_header=x_signature,
            timestamp_header=x_timestamp,
            current_secret=_extract_secret(settings.webhook_hmac_secret_current),
            previous_secret=_extract_secret(settings.webhook_hmac_secret_previous),
            max_skew_seconds=WEBHOOK_MAX_SKEW_SECONDS,
            max_body_bytes=MAX_WEBHOOK_BODY_BYTES,
        )
    except WebhookVerificationError as exc:
        _logger.warning(
            "webhook.verification_failed",
            extra={"fields": {"provider": normalized_provider, "reason": str(exc)}},
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Webhook signature verification failed",
        ) from exc

    try:
        decoded_body = raw_body.decode("utf-8")
        payload = json.loads(decoded_body, parse_constant=_reject_non_standard_constant)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid JSON payload",
        ) from exc

    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Webhook payload must be a JSON object",
        )

    event_id = _resolve_event_id(x_event_id, payload.get("event_id"))

    if publisher is not None:
        await publisher.enqueue_courier_event(
            event_id=event_id,
            payload={"provider": normalized_provider, "body": payload},
        )

    response.headers["Cache-Control"] = "no-store"
    return WebhookAcceptedResponse(status="accepted", event_id=event_id)
