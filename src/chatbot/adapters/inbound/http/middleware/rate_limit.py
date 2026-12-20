from __future__ import annotations

from fastapi import HTTPException, Request, status

from chatbot.application.ports.rate_limiter import RateLimiter
from chatbot.config.settings import Settings


def extract_client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For", "").strip()
    if forwarded:
        first_hop = forwarded.split(",", 1)[0].strip()
        if first_hop:
            return first_hop
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


async def enforce_rate_limit(
    request: Request,
    rate_limiter: RateLimiter | None,
    settings: Settings,
    session_id: str | None = None,
    window_seconds: int = 60,
) -> None:
    if rate_limiter is None:
        if settings.is_production:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Rate limiter is not configured",
            )
        return

    headers = {"Retry-After": str(window_seconds)}
    client_ip = extract_client_ip(request)
    ip_limit = max(settings.rate_limit_per_session_per_min * 2, 120)
    if not await rate_limiter.allow(f"rl:ip:{client_ip}", ip_limit, window_seconds):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests from this IP",
            headers=headers,
        )

    if session_id:
        session_limit = settings.rate_limit_per_session_per_min
        if not await rate_limiter.allow(f"rl:session:{session_id}", session_limit, window_seconds):
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests for this session",
                headers=headers,
            )
