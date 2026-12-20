from __future__ import annotations

from typing import Any, cast

from fastapi import Depends, HTTPException, Request, status

from chatbot.adapters.inbound.http.middleware.auth import optional_user_id
from chatbot.application.ports.event_publisher import EventPublisher
from chatbot.application.ports.rate_limiter import RateLimiter
from chatbot.application.services.chat_service import ChatService
from chatbot.application.services.consent_service import ConsentService

_WWW_AUTHENTICATE_HEADERS = {"WWW-Authenticate": "Bearer"}


def _resolve_from_state(request: Request, name: str) -> Any:
    direct = getattr(request.app.state, name, None)
    if direct is not None:
        return direct
    container = getattr(request.app.state, "container", None)
    if container is not None:
        return getattr(container, name, None)
    return None


def get_settings(request: Request) -> Any:
    resolved = _resolve_from_state(request, "settings")
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Application settings are not configured",
        )
    return resolved


def get_chat_service(request: Request) -> ChatService:
    service = _resolve_from_state(request, "chat_service")
    if service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Chat service is not configured",
        )
    return cast(ChatService, service)


def get_consent_service(request: Request) -> ConsentService:
    service = _resolve_from_state(request, "consent_service")
    if service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Consent service is not configured",
        )
    return cast(ConsentService, service)


def get_rate_limiter(request: Request) -> RateLimiter | None:
    limiter = _resolve_from_state(request, "rate_limiter")
    return cast(RateLimiter | None, limiter)


def get_event_publisher(request: Request) -> EventPublisher | None:
    publisher = _resolve_from_state(request, "event_publisher")
    if publisher is None and bool(getattr(get_settings(request), "is_production", False)):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Event publisher is not configured",
        )
    return cast(EventPublisher | None, publisher)


async def require_user_id(
    user_id: str | None = Depends(optional_user_id),
) -> str:
    cleaned = user_id.strip() if isinstance(user_id, str) else ""
    if not cleaned:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers=_WWW_AUTHENTICATE_HEADERS,
        )
    return cleaned
