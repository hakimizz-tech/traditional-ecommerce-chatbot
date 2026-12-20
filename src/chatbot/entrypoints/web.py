from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from chatbot.entrypoints.container import Container, build_container


def create_app(container: Container | None = None) -> FastAPI:
    resolved = container or build_container()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.container = resolved
        yield

    application = FastAPI(
        title="Ecommerce Navigation Chatbot",
        version=resolved.settings.active_flow_version,
        lifespan=lifespan,
    )

    @application.get("/healthz", tags=["health"])
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @application.get("/readyz", tags=["health"])
    async def readyz() -> dict[str, str]:
        return {
            "status": "ready",
            "active_flow_version": resolved.flow_registry.active_version,
        }

    return application


app = create_app()
