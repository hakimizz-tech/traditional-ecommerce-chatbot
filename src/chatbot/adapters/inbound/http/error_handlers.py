from __future__ import annotations

import re

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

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
_SAFE_REQUEST_ID_RE = re.compile(r"\A[A-Za-z0-9._\-]{1,128}\Z")
_STRIPPED_HEADERS = frozenset({"content-length", "content-type"})

_STATUS_ERROR_CODES: dict[int, str] = {
    status.HTTP_400_BAD_REQUEST: "bad_request",
    status.HTTP_401_UNAUTHORIZED: "unauthorized",
    status.HTTP_403_FORBIDDEN: "not_authorised",
    status.HTTP_404_NOT_FOUND: "not_found",
    status.HTTP_405_METHOD_NOT_ALLOWED: "method_not_allowed",
    413: "payload_too_large",
    status.HTTP_415_UNSUPPORTED_MEDIA_TYPE: "unsupported_media_type",
    422: "validation_error",
    status.HTTP_423_LOCKED: "otp_locked",
    status.HTTP_429_TOO_MANY_REQUESTS: "rate_limited",
    status.HTTP_500_INTERNAL_SERVER_ERROR: "internal_error",
    status.HTTP_503_SERVICE_UNAVAILABLE: "service_unavailable",
}


def _request_id(request: Request) -> str:
    state_id = getattr(request.state, "request_id", "")
    candidate = state_id if isinstance(state_id, str) and state_id else get_correlation_id()
    if isinstance(candidate, str) and _SAFE_REQUEST_ID_RE.fullmatch(candidate):
        return candidate
    return ""


def _error_response(
    request: Request,
    status_code: int,
    error_code: str,
    message: str,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    req_id = _request_id(request)
    merged_headers = dict(headers) if headers else {}
    merged_headers["Cache-Control"] = "no-store"
    if req_id:
        merged_headers["X-Request-ID"] = req_id

    body = ErrorResponse(
        error=error_code,
        message=message,
        request_id=req_id,
    )
    return JSONResponse(status_code=status_code, content=body.model_dump(), headers=merged_headers)


async def _handle_validation_error(request: Request, exc: Exception) -> JSONResponse:
    fields: list[dict[str, str]] = []
    if isinstance(exc, RequestValidationError):
        for err in exc.errors():
            loc = ".".join(str(part) for part in err.get("loc", ()))
            fields.append({"loc": loc, "type": str(err.get("type", ""))})
    _logger.info(
        "http.validation_error",
        extra={
            "fields": {
                "request_id": _request_id(request),
                "path": request.url.path,
                "errors": fields,
            }
        },
    )
    return _error_response(
        request=request,
        status_code=422,
        error_code="validation_error",
        message="Request validation failed.",
    )


async def _handle_http_exception(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, StarletteHTTPException):
        return await _handle_unexpected_error(request, exc)

    status_code = exc.status_code
    error_code = _STATUS_ERROR_CODES.get(
        status_code,
        "internal_error" if status_code >= 500 else "http_error",
    )
    headers = (
        {k: v for k, v in exc.headers.items() if k.lower() not in _STRIPPED_HEADERS}
        if exc.headers
        else None
    )
    if status_code >= 500 and status_code != status.HTTP_503_SERVICE_UNAVAILABLE:
        _logger.error(
            "http.server_error",
            extra={
                "fields": {
                    "request_id": _request_id(request),
                    "status_code": status_code,
                    "path": request.url.path,
                }
            },
        )
        message = "An unexpected error occurred."
    elif (
        isinstance(exc.detail, str)
        and exc.detail.strip()
        and (status_code < 500 or "://" not in exc.detail)
    ):
        message = exc.detail
    else:
        message = "Request could not be processed."

    return _error_response(
        request=request,
        status_code=status_code,
        error_code=error_code,
        message=message,
        headers=headers,
    )


async def _handle_rate_limited(request: Request, exc: Exception) -> JSONResponse:
    _logger.info(
        "http.domain_error",
        extra={
            "fields": {
                "request_id": _request_id(request),
                "error_type": type(exc).__name__,
                "path": request.url.path,
            }
        },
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
        extra={
            "fields": {
                "request_id": _request_id(request),
                "error_type": type(exc).__name__,
                "path": request.url.path,
            }
        },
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
        extra={
            "fields": {
                "request_id": _request_id(request),
                "error_type": type(exc).__name__,
                "path": request.url.path,
            }
        },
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
        extra={
            "fields": {
                "request_id": _request_id(request),
                "error_type": type(exc).__name__,
                "path": request.url.path,
            }
        },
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
        extra={
            "fields": {
                "request_id": _request_id(request),
                "error_type": type(exc).__name__,
                "path": request.url.path,
            }
        },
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
        extra={
            "fields": {
                "request_id": _request_id(request),
                "error_type": type(exc).__name__,
                "path": request.url.path,
            }
        },
    )
    return _error_response(
        request=request,
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        error_code="internal_error",
        message="An unexpected error occurred.",
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(RequestValidationError, _handle_validation_error)
    app.add_exception_handler(StarletteHTTPException, _handle_http_exception)
    app.add_exception_handler(RateLimited, _handle_rate_limited)
    app.add_exception_handler(OtpLocked, _handle_otp_locked)
    app.add_exception_handler(NotAuthorised, _handle_not_authorised)
    app.add_exception_handler(IntegrationUnavailable, _handle_integration_unavailable)
    app.add_exception_handler(ChatbotError, _handle_chatbot_error)
    app.add_exception_handler(Exception, _handle_unexpected_error)
