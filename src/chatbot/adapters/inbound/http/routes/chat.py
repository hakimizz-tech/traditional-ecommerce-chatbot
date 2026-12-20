from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from chatbot.adapters.inbound.http.deps import (
    get_chat_service,
    get_rate_limiter,
    get_settings,
)
from chatbot.adapters.inbound.http.middleware.auth import optional_user_id
from chatbot.adapters.inbound.http.middleware.idempotency import (
    MAX_IDEMPOTENCY_KEY_LEN,
    extract_idempotency_key,
)
from chatbot.adapters.inbound.http.middleware.rate_limit import (
    RateLimitSettings,
    enforce_rate_limit,
)
from chatbot.adapters.inbound.http.renderers.widget import render_widget_response
from chatbot.adapters.inbound.http.schemas.chat import ChatEventRequest, ChatEventResponse
from chatbot.application.dto import ChatEventCommand
from chatbot.application.ports.rate_limiter import RateLimiter
from chatbot.application.services.chat_service import ChatService

router = APIRouter(prefix="/chat", tags=["chat"])

_SINGLE_LINE_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_MULTI_LINE_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SAFE_MESSAGE_ID_RE = re.compile(rf"\A[A-Za-z0-9._\-]{{1,{MAX_IDEMPOTENCY_KEY_LEN}}}\Z")
_SAFE_CHANNEL_RE = re.compile(r"\A[a-z0-9][a-z0-9_\-]{0,31}\Z")


def _clean_required_field(value: str, field_name: str) -> str:
    if _SINGLE_LINE_CTRL_RE.search(value):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid {field_name}",
        )
    cleaned = value.strip()
    if not cleaned:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{field_name} must not be empty",
        )
    return cleaned


def _clean_optional_single_line(value: str | None, field_name: str) -> str | None:
    if value is None:
        return None
    if _SINGLE_LINE_CTRL_RE.search(value):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid {field_name}",
        )
    cleaned = value.strip()
    return cleaned or None


def _clean_single_line(value: str, field_name: str) -> str:
    if _SINGLE_LINE_CTRL_RE.search(value):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid {field_name}",
        )
    return value.strip()


def _clean_text(value: str) -> str:
    if _MULTI_LINE_CTRL_RE.search(value):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid text field",
        )
    return value.strip()


def _validate_message_id(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if not _SAFE_MESSAGE_ID_RE.fullmatch(cleaned):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid message_id",
        )
    return cleaned


def _normalize_channel(value: str) -> str:
    cleaned = value.strip().lower()
    if not cleaned:
        return "widget"
    if not _SAFE_CHANNEL_RE.fullmatch(cleaned):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid channel",
        )
    return cleaned


@router.post("/events", response_model=ChatEventResponse)
async def post_chat_event(
    body: ChatEventRequest,
    request: Request,
    response: Response,
    chat_service: ChatService = Depends(get_chat_service),
    rate_limiter: RateLimiter | None = Depends(get_rate_limiter),
    settings: RateLimitSettings = Depends(get_settings),
    user_id: str | None = Depends(optional_user_id),
    idem_key: str | None = Depends(extract_idempotency_key),
) -> ChatEventResponse:
    session_id = _clean_required_field(body.session_id, "session_id")
    message_id = _validate_message_id(body.message_id) or idem_key
    locale = _clean_optional_single_line(body.locale, "locale")
    payload = _clean_single_line(body.payload, "payload")
    text = _clean_text(body.text)
    action_token = _clean_optional_single_line(body.action_token, "action_token")
    channel = _normalize_channel(body.channel)

    await enforce_rate_limit(
        request=request,
        rate_limiter=rate_limiter,
        settings=settings,
        session_id=session_id,
    )
    command = ChatEventCommand(
        session_id=session_id,
        message_id=message_id,
        user_id=user_id,
        locale=locale,
        payload=payload,
        text=text,
        action_token=action_token,
        channel=channel,
    )
    result = await chat_service.handle_event(command)
    response.headers["Cache-Control"] = "no-store"
    return ChatEventResponse.model_validate(render_widget_response(result))
