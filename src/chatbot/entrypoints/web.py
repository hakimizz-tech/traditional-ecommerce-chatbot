from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from chatbot.adapters.inbound.http.app import create_app as create_http_app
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

    application = create_http_app(
        settings=resolved.settings,
        lifespan=lifespan,
    )
    _bind_state(application, resolved)
    return application


app = create_app()
