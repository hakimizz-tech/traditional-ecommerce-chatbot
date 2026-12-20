from __future__ import annotations

import asyncio
import inspect
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from fastapi import APIRouter, Request, Response, status
from fastapi.responses import JSONResponse

from chatbot.adapters.inbound.http.schemas.common import HealthResponse, ReadyResponse
from chatbot.observability.logging import get_logger

router = APIRouter(tags=["health"])

_logger = get_logger("chatbot.http.health")
_READINESS_TIMEOUT_SECONDS = 1.0
_NO_STORE_HEADERS = {"Cache-Control": "no-store"}

ReadinessCheck = Callable[[], bool | Awaitable[bool]]


def _resolve_readiness_checks(request: Request) -> Mapping[str, ReadinessCheck] | None:
    direct = getattr(request.app.state, "readiness_checks", None)
    if isinstance(direct, Mapping):
        return direct
    container = getattr(request.app.state, "container", None)
    if container is not None:
        nested = getattr(container, "readiness_checks", None)
        if isinstance(nested, Mapping):
            return nested
    return None


async def _run_check(name: str, check: Any) -> bool:
    if not callable(check):
        _logger.warning("health.readiness_invalid_check", extra={"fields": {"check": name}})
        return False
    try:
        outcome = check()
        if inspect.isawaitable(outcome):
            return bool(await asyncio.wait_for(outcome, timeout=_READINESS_TIMEOUT_SECONDS))
        return bool(outcome)
    except Exception as exc:
        _logger.warning(
            "health.readiness_failed",
            extra={"fields": {"check": name, "error_type": type(exc).__name__}},
        )
        return False


@router.get("/healthz", response_model=HealthResponse)
async def healthz(response: Response) -> HealthResponse:
    response.headers["Cache-Control"] = "no-store"
    return HealthResponse(status="ok")


@router.get("/readyz", response_model=ReadyResponse)
async def readyz(request: Request, response: Response) -> ReadyResponse | JSONResponse:
    checks = _resolve_readiness_checks(request)
    if checks:
        for name, check in checks.items():
            if not await _run_check(str(name), check):
                return JSONResponse(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    content={"status": "not_ready"},
                    headers=_NO_STORE_HEADERS,
                )

    response.headers["Cache-Control"] = "no-store"
    return ReadyResponse(status="ready")
