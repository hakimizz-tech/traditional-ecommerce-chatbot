from __future__ import annotations

import os
from typing import Any

from fastapi import FastAPI

from chatbot.adapters.inbound.http.error_handlers import register_error_handlers
from chatbot.adapters.inbound.http.middleware.request_id import RequestIdMiddleware
from chatbot.adapters.inbound.http.routes import chat, consent, health, privacy, webhooks

_DEFAULT_FLOW_VERSION = "2026.12.1"


def _resolve_version(settings: Any | None) -> str:
    configured = getattr(settings, "active_flow_version", None)
    if isinstance(configured, str) and configured.strip():
        return configured.strip()
    return os.getenv("ACTIVE_FLOW_VERSION", _DEFAULT_FLOW_VERSION).strip() or _DEFAULT_FLOW_VERSION


def _resolve_is_production(settings: Any | None) -> bool:
    if settings is not None:
        return bool(getattr(settings, "is_production", False))
    return os.getenv("APP_ENV", "development").strip().lower() in {"production", "prod"}


def create_app(
    settings: Any | None = None,
    *,
    lifespan: Any | None = None,
    include_docs: bool | None = None,
) -> FastAPI:
    version = _resolve_version(settings)
    is_prod = _resolve_is_production(settings)
    enable_docs = (not is_prod) if include_docs is None else include_docs

    app = FastAPI(
        title="Ecommerce Navigation Chatbot",
        version=version,
        lifespan=lifespan,
        docs_url="/docs" if enable_docs else None,
        redoc_url="/redoc" if enable_docs else None,
        openapi_url="/openapi.json" if enable_docs else None,
    )
    if settings is not None:
        app.state.settings = settings
    app.add_middleware(RequestIdMiddleware)
    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(chat.router, prefix="/v1")
    app.include_router(webhooks.router)
    app.include_router(consent.router, prefix="/v1")
    app.include_router(privacy.router, prefix="/v1")
    return app
