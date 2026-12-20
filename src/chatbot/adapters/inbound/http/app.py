from __future__ import annotations

from fastapi import FastAPI

from chatbot.adapters.inbound.http.error_handlers import register_error_handlers
from chatbot.adapters.inbound.http.middleware.request_id import RequestIdMiddleware
from chatbot.adapters.inbound.http.routes import chat, consent, health, privacy, webhooks
from chatbot.config.settings import load_settings


def create_app() -> FastAPI:
    settings = load_settings()
    app = FastAPI(
        title="Ecommerce Navigation Chatbot",
        version=settings.active_flow_version,
    )
    app.state.settings = settings
    app.add_middleware(RequestIdMiddleware)
    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(chat.router, prefix="/v1")
    app.include_router(webhooks.router)
    app.include_router(consent.router, prefix="/v1")
    app.include_router(privacy.router, prefix="/v1")
    return app
