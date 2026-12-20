from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from chatbot.adapters.inbound.http.deps import (
    get_chat_service,
    get_rate_limiter,
    get_settings,
)
from chatbot.adapters.inbound.http.middleware.auth import optional_user_id
from chatbot.adapters.inbound.http.middleware.idempotency import extract_idempotency_key
from chatbot.adapters.inbound.http.middleware.rate_limit import enforce_rate_limit
from chatbot.adapters.inbound.http.renderers.widget import render_widget_response
from chatbot.adapters.inbound.http.schemas.chat import ChatEventRequest, ChatEventResponse
from chatbot.application.dto import ChatEventCommand
from chatbot.application.ports.rate_limiter import RateLimiter
from chatbot.application.services.chat_service import ChatService
from chatbot.config.settings import Settings

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("/events", response_model=ChatEventResponse)
async def post_chat_event(
    body: ChatEventRequest,
    request: Request,
    chat_service: ChatService = Depends(get_chat_service),
    rate_limiter: RateLimiter | None = Depends(get_rate_limiter),
    settings: Settings = Depends(get_settings),
    user_id: str | None = Depends(optional_user_id),
    idem_key: str | None = Depends(extract_idempotency_key),
) -> ChatEventResponse:
    await enforce_rate_limit(
        request=request,
        rate_limiter=rate_limiter,
        settings=settings,
        session_id=body.session_id,
    )
    command = ChatEventCommand(
        session_id=body.session_id,
        message_id=body.message_id or idem_key,
        user_id=user_id,
        locale=body.locale,
        payload=body.payload,
        text=body.text,
        action_token=body.action_token,
        channel=body.channel,
    )
    result = await chat_service.handle_event(command)
    return ChatEventResponse.model_validate(render_widget_response(result))
