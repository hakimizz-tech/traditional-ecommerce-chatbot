from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from chatbot.adapters.inbound.http.error_handlers import register_error_handlers
from chatbot.adapters.inbound.http.middleware.request_id import RequestIdMiddleware
from chatbot.adapters.inbound.http.routes import chat, consent, health, privacy, webhooks
from chatbot.entrypoints.container import Container, build_container


def _bind_state(app: FastAPI, container: Container) -> None:
    app.state.container = container
    for attr in (
        "settings",
        "readiness_checks",
        "chat_service",
        "consent_service",
        "rate_limiter",
        "event_publisher",
    ):
        value = getattr(container, attr, None)
        if value is not None:
            setattr(app.state, attr, value)


def create_app(container: Container | None = None) -> FastAPI:
    owns_container = container is None
    resolved = container or build_container()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        _bind_state(app, resolved)
        try:
            yield
        finally:
            aclose = getattr(resolved, "aclose", None)
            if owns_container and callable(aclose):
                await aclose()

    application = FastAPI(
        title="Ecommerce Navigation Chatbot",
        version=resolved.settings.active_flow_version,
        lifespan=lifespan,
    )
    _bind_state(application, resolved)
    application.add_middleware(RequestIdMiddleware)
    register_error_handlers(application)
    application.include_router(health.router)
    application.include_router(chat.router, prefix="/v1")
    application.include_router(webhooks.router)
    application.include_router(consent.router, prefix="/v1")
    application.include_router(privacy.router, prefix="/v1")
    return application


app = create_app()
