from __future__ import annotations

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str


class ReadyResponse(BaseModel):
    status: str


class ErrorResponse(BaseModel):
    error: str
    message: str
    request_id: str = ""
