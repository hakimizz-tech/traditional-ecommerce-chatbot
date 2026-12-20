from __future__ import annotations

import importlib
import inspect
import os
import re
from collections.abc import Awaitable
from typing import Any, Protocol

from fastapi import Header, HTTPException, Request, status

from chatbot.observability.logging import get_logger

_logger = get_logger("chatbot.http.auth")

_MAX_BEARER_TOKEN_LEN = 4096
_MAX_USER_ID_LEN = 128
_ALLOWED_JWT_ALGORITHMS = ("RS256", "ES256", "EdDSA")
_BEARER_TOKEN_RE = re.compile(r"\A[A-Za-z0-9\-._~+/]+=*\Z")
_WWW_AUTHENTICATE_HEADERS = {"WWW-Authenticate": "Bearer"}


class TokenVerifier(Protocol):
    def verify(self, token: str) -> str | None | Awaitable[str | None]: ...


def _resolve_state_attr(request: Request, name: str) -> Any:
    direct = getattr(request.app.state, name, None)
    if direct is not None:
        return direct
    container = getattr(request.app.state, "container", None)
    if container is not None:
        return getattr(container, name, None)
    return None


def _extract_secret(value: Any) -> str:
    if value is None:
        return ""
    getter = getattr(value, "get_secret_value", None)
    raw = getter() if callable(getter) else value
    return raw.strip() if isinstance(raw, str) else ""


def _normalize_user_id(raw: Any) -> str | None:
    if not isinstance(raw, str):
        return None
    cleaned = raw.strip()
    if not cleaned or len(cleaned) > _MAX_USER_ID_LEN:
        return None
    return cleaned


def extract_bearer_token(authorization: str) -> str:
    trimmed = authorization.strip(" \t")
    parts = trimmed.split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authorization header",
            headers=_WWW_AUTHENTICATE_HEADERS,
        )
    token = parts[1].strip(" \t")
    if not token or len(token) > _MAX_BEARER_TOKEN_LEN or not _BEARER_TOKEN_RE.fullmatch(token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid bearer token format",
            headers=_WWW_AUTHENTICATE_HEADERS,
        )
    return token


async def _verify_with_custom_verifier(verifier: Any, token: str) -> str:
    verify_fn = getattr(verifier, "verify", verifier)
    if not callable(verify_fn):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication verifier is misconfigured",
        )
    try:
        result = verify_fn(token)
        resolved = await result if inspect.isawaitable(result) else result
    except (ValueError, PermissionError, LookupError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers=_WWW_AUTHENTICATE_HEADERS,
        ) from exc
    except Exception as exc:
        _logger.error("auth.verifier_error", extra={"fields": {"error_type": type(exc).__name__}})
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service is temporarily unavailable",
        ) from exc

    user_id = _normalize_user_id(resolved)
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers=_WWW_AUTHENTICATE_HEADERS,
        )
    return user_id


def _verify_with_jwt_public_key(token: str, public_key: str, settings: Any) -> str:
    try:
        jwt_mod = importlib.import_module("jwt")
    except ModuleNotFoundError as exc:
        _logger.error("auth.pyjwt_missing")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="JWT verification library is not installed",
        ) from exc

    decode_kwargs: dict[str, Any] = {
        "algorithms": list(_ALLOWED_JWT_ALGORITHMS),
        "options": {"require": ["exp", "sub"]},
    }
    issuer = getattr(settings, "jwt_issuer", None)
    if isinstance(issuer, str) and issuer.strip():
        decode_kwargs["issuer"] = issuer.strip()
    audience = getattr(settings, "jwt_audience", None)
    if isinstance(audience, str) and audience.strip():
        decode_kwargs["audience"] = audience.strip()

    jwt_error_cls = getattr(jwt_mod, "PyJWTError", ValueError)
    try:
        claims = jwt_mod.decode(token, public_key, **decode_kwargs)
    except jwt_error_cls as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers=_WWW_AUTHENTICATE_HEADERS,
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers=_WWW_AUTHENTICATE_HEADERS,
        ) from exc

    if not isinstance(claims, dict):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token claims",
            headers=_WWW_AUTHENTICATE_HEADERS,
        )
    user_id = _normalize_user_id(claims.get("sub"))
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token subject",
            headers=_WWW_AUTHENTICATE_HEADERS,
        )
    return user_id


async def optional_user_id(
    request: Request,
    authorization: str | None = Header(default=None),
) -> str | None:
    if authorization is None or not authorization.strip(" \t"):
        return None

    token = extract_bearer_token(authorization)
    verifier = _resolve_state_attr(request, "token_verifier")
    if verifier is not None:
        return await _verify_with_custom_verifier(verifier, token)

    settings = _resolve_state_attr(request, "settings")
    public_key = _extract_secret(getattr(settings, "jwt_public_key", None))
    if not public_key:
        public_key = os.getenv("JWT_PUBLIC_KEY", "").strip()
    if public_key:
        return _verify_with_jwt_public_key(token, public_key, settings)

    _logger.warning("auth.verifier_missing")
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Authentication verifier is not configured",
    )
