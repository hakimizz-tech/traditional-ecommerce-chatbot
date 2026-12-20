from __future__ import annotations

from fastapi import APIRouter

from chatbot.adapters.inbound.http.schemas.common import HealthResponse, ReadyResponse

router = APIRouter(tags=["health"])


@router.get("/healthz", response_model=HealthResponse)
async def healthz() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get("/readyz", response_model=ReadyResponse)
async def readyz() -> ReadyResponse:
    return ReadyResponse(status="ready")
