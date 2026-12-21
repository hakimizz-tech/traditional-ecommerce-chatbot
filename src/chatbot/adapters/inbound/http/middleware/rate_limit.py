"""Apply per-IP and per-session request limits using the configured limiter."""

from __future__ import annotations

import hashlib
import ipaddress
import os
import re
from typing import Any, Protocol

from fastapi import HTTPException, Request, status

from chatbot.application.ports.rate_limiter import RateLimiter
from chatbot.observability.logging import get_logger

_logger = get_logger("chatbot.http.rate_limit")

_SAFE_KEY_PART_RE = re.compile(r"\A[A-Za-z0-9._\-]{1,128}\Z")


class RateLimitSettings(Protocol):
    """Settings required by the HTTP rate-limit middleware."""

    @property
    def is_production(self) -> bool: ...

    @property
    def rate_limit_per_session_per_min(self) -> int: ...


def _resolve_trusted_proxy_hops(settings: Any = None, explicit_hops: int | None = None) -> int:
    """Return a non-negative trusted-proxy hop count from explicit or configured settings."""
    if explicit_hops is not None:
        return max(0, explicit_hops)
    configured = getattr(settings, "trusted_proxy_hops", None)
    if isinstance(configured, int) and not isinstance(configured, bool):
        return max(0, configured)
    raw_env = os.getenv("TRUSTED_PROXY_HOPS", "0").strip()
    try:
        return max(0, int(raw_env))
    except ValueError:
        return 0


def _normalize_ip(raw: str) -> str | None:
    """Normalize an IPv4 or IPv6 address, optionally removing its port."""
    candidate = raw.strip(" \t")
    if not candidate:
        return None
    if candidate.startswith("["):
        end_bracket = candidate.find("]")
        if end_bracket == -1:
            return None
        host_part = candidate[1:end_bracket]
        suffix = candidate[end_bracket + 1 :]
        if suffix and not (suffix.startswith(":") and suffix[1:].isdigit()):
            return None
        candidate = host_part
    elif candidate.count(":") == 1:
        host_part, port_part = candidate.split(":", 1)
        if port_part.isdigit():
            candidate = host_part
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return None


def _session_rate_key(session_id: str) -> str:
    """Build a bounded rate-limit key, hashing session IDs with unsafe characters."""
    cleaned = session_id.strip(" \t")
    if _SAFE_KEY_PART_RE.fullmatch(cleaned):
        return f"rl:session:{cleaned}"
    digest = hashlib.sha256(cleaned.encode("utf-8")).hexdigest()
    return f"rl:session:sha256:{digest}"


def extract_client_ip(request: Request, trusted_proxy_hops: int | None = None) -> str:
    """Resolve the client IP, consulting forwarded headers only for trusted proxies."""
    hops = _resolve_trusted_proxy_hops(explicit_hops=trusted_proxy_hops)
    if hops > 0:
        raw_headers = request.headers.getlist("x-forwarded-for")
        entries = [
            item
            for header_val in raw_headers
            for raw_item in header_val.split(",")
            if (item := raw_item.strip(" \t"))
        ]
        if entries:
            # Count trusted proxies from the right, where the nearest proxy appends its address.
            target = entries[-hops] if len(entries) >= hops else entries[0]
            normalized = _normalize_ip(target)
            if normalized is not None:
                return normalized

    if request.client and request.client.host:
        normalized_host = _normalize_ip(request.client.host)
        if normalized_host is not None:
            return normalized_host
    return "unknown"


async def _check_limit(
    rate_limiter: RateLimiter,
    key: str,
    limit: int,
    window_seconds: int,
    scope: str,
    detail: str,
    fail_open: bool,
) -> None:
    """Consume one fixed-window allowance and translate denial or store failure to HTTP errors."""
    try:
        allowed = await rate_limiter.allow(key, limit, window_seconds)
    except Exception as exc:
        _logger.warning(
            "rate_limit.store_error",
            extra={"fields": {"scope": scope, "error_type": type(exc).__name__}},
        )
        if fail_open:
            return
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Rate limiter is temporarily unavailable",
            headers={"Retry-After": str(window_seconds)},
        ) from exc

    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=detail,
            headers={
                "Retry-After": str(window_seconds),
                "X-RateLimit-Limit": str(limit),
                "X-RateLimit-Remaining": "0",
            },
        )


async def enforce_rate_limit(
    request: Request,
    rate_limiter: RateLimiter | None,
    settings: RateLimitSettings,
    session_id: str | None = None,
    window_seconds: int = 60,
    trusted_proxy_hops: int | None = None,
    fail_open: bool = False,
) -> None:
    """Enforce IP and optional session limits for a request.

    The limiter uses atomic fixed-window counters with a TTL supplied by its
    backend. Store failures fail closed by default; development requests bypass
    limiting only when no limiter is configured.
    """
    if rate_limiter is None:
        if settings.is_production:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Rate limiter is not configured",
            )
        return

    window = max(1, window_seconds)
    hops = _resolve_trusted_proxy_hops(settings=settings, explicit_hops=trusted_proxy_hops)
    client_ip = extract_client_ip(request, trusted_proxy_hops=hops)
    session_limit = max(1, int(settings.rate_limit_per_session_per_min))
    ip_limit = max(session_limit * 2, 120)

    # Apply the broader IP limit first, then the stricter session limit.
    await _check_limit(
        rate_limiter=rate_limiter,
        key=f"rl:ip:{client_ip}",
        limit=ip_limit,
        window_seconds=window,
        scope="ip",
        detail="Too many requests from this IP",
        fail_open=fail_open,
    )

    if session_id and session_id.strip(" \t"):
        await _check_limit(
            rate_limiter=rate_limiter,
            key=_session_rate_key(session_id),
            limit=session_limit,
            window_seconds=window,
            scope="session",
            detail="Too many requests for this session",
            fail_open=fail_open,
        )
