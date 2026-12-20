from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status

from chatbot.adapters.inbound.http.deps import get_event_publisher, get_settings
from chatbot.adapters.inbound.http.schemas.webhooks import WebhookAcceptedResponse
from chatbot.application.ports.event_publisher import EventPublisher
from chatbot.config.constants import MAX_WEBHOOK_BODY_BYTES, WEBHOOK_MAX_SKEW_SECONDS
from chatbot.config.settings import Settings
from chatbot.security.webhook_hmac import WebhookVerificationError, verify_webhook_signature

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


@router.post(
    "/courier/{provider}",
    response_model=WebhookAcceptedResponse,
    status_code=status.HTTP_200_OK,
)
async def receive_courier_webhook(
    provider: str,
    request: Request,
    settings: Settings = Depends(get_settings),
    publisher: EventPublisher | None = Depends(get_event_publisher),
    content_type: str = Header(default=""),
    content_length: str = Header(default="", alias="Content-Length"),
    x_signature: str = Header(default="", alias="X-Signature"),
    x_timestamp: str = Header(default="", alias="X-Timestamp"),
    x_event_id: str = Header(default="", alias="X-Event-Id"),
) -> WebhookAcceptedResponse:
    if "application/json" not in content_type.lower():
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Content-Type must be application/json",
        )

    if content_length.isdigit() and int(content_length) > MAX_WEBHOOK_BODY_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Webhook body exceeds allowed size",
        )

    raw_body = await request.body()
    if len(raw_body) > MAX_WEBHOOK_BODY_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Webhook body exceeds allowed size",
        )

    try:
        verify_webhook_signature(
            raw_body=raw_body,
            signature_header=x_signature,
            timestamp_header=x_timestamp,
            current_secret=settings.webhook_hmac_secret_current.get_secret_value(),
            previous_secret=settings.webhook_hmac_secret_previous.get_secret_value(),
            max_skew_seconds=WEBHOOK_MAX_SKEW_SECONDS,
            max_body_bytes=MAX_WEBHOOK_BODY_BYTES,
        )
    except WebhookVerificationError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc

    try:
        payload = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid JSON payload",
        ) from exc

    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Webhook payload must be a JSON object",
        )

    event_id = x_event_id.strip() or str(payload.get("event_id", "")).strip()
    if not event_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing event_id")

    if publisher is not None:
        await publisher.enqueue_courier_event(
            event_id=event_id,
            payload={"provider": provider, "body": payload},
        )

    return WebhookAcceptedResponse(status="accepted", event_id=event_id)
