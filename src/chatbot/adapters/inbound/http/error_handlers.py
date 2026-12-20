from __future__ import annotations

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from chatbot.adapters.inbound.http.schemas.common import ErrorResponse
from chatbot.domain.errors import (
    ChatbotError,
    IntegrationUnavailable,
    NotAuthorised,
    OtpLocked,
    RateLimited,
)
from chatbot.observability.logging import get_logger
from chatbot.observability.tracing import get_correlation_id

_logger = get_logger("chatbot.http.errors")


def _request_id(request: Request) -> str:
    state_id = getattr(request.state, "request_id", "")
    if isinstance(state_id, str) and state_id:
        return state_id
    return get_correlation_id()


def _error_response(
    request: Request,
    status_code: int,
    error_code: str,
    message: str,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body = ErrorResponse(
        error=error_code,
        message=message,
        request_id=_request_id(request),
    )
    return JSONResponse(status_code=status_code, content=body.model_dump(), headers=headers)


async def _handle_rate_limited(request: Request, exc: Exception) -> JSONResponse:
    _logger.info(
        "http.domain_error",
        extra={"fields": {"error_type": type(exc).__name__, "path": request.url.path}},
    )
    return _error_response(
        request=request,
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        error_code="rate_limited",
        message="Too many requests. Please try again shortly.",
        headers={"Retry-After": "60"},
    )


async def _handle_otp_locked(request: Request, exc: Exception) -> JSONResponse:
    _logger.warning(
        "http.domain_error",
        extra={"fields": {"error_type": type(exc).__name__, "path": request.url.path}},
    )
    return _error_response(
        request=request,
        status_code=status.HTTP_423_LOCKED,
        error_code="otp_locked",
        message="Verification attempts exceeded. Please contact support.",
    )


async def _handle_not_authorised(request: Request, exc: Exception) -> JSONResponse:
    _logger.info(
        "http.domain_error",
        extra={"fields": {"error_type": type(exc).__name__, "path": request.url.path}},
    )
    return _error_response(
        request=request,
        status_code=status.HTTP_403_FORBIDDEN,
        error_code="not_authorised",
        message="You are not authorised to perform this action.",
    )


async def _handle_integration_unavailable(request: Request, exc: Exception) -> JSONResponse:
    _logger.error(
        "http.domain_error",
        extra={"fields": {"error_type": type(exc).__name__, "path": request.url.path}},
    )
    return _error_response(
        request=request,
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        error_code="service_unavailable",
        message="A downstream service is temporarily unavailable.",
    )


async def _handle_chatbot_error(request: Request, exc: Exception) -> JSONResponse:
    _logger.error(
        "http.domain_error",
        extra={"fields": {"error_type": type(exc).__name__, "path": request.url.path}},
    )
    return _error_response(
        request=request,
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        error_code="application_error",
        message="Unable to complete request.",
    )


async def _handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    _logger.error(
        "http.unhandled_error",
        extra={"fields": {"error_type": type(exc).__name__, "path": request.url.path}},
    )
    return _error_response(
        request=request,
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        error_code="internal_error",
        message="An unexpected error occurred.",
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(RateLimited, _handle_rate_limited)
    app.add_exception_handler(OtpLocked, _handle_otp_locked)
    app.add_exception_handler(NotAuthorised, _handle_not_authorised)
    app.add_exception_handler(IntegrationUnavailable, _handle_integration_unavailable)
    app.add_exception_handler(ChatbotError, _handle_chatbot_error)
    app.add_exception_handler(Exception, _handle_unexpected_error)
