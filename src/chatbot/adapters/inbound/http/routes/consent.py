from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from chatbot.adapters.inbound.http.deps import (
    get_consent_service,
    get_rate_limiter,
    get_settings,
    require_user_id,
)
from chatbot.adapters.inbound.http.middleware.rate_limit import (
    RateLimitSettings,
    enforce_rate_limit,
)
from chatbot.adapters.inbound.http.schemas.consent import ConsentRequest, ConsentResponse
from chatbot.application.ports.rate_limiter import RateLimiter
from chatbot.application.services.consent_service import ConsentService
from chatbot.domain.consent import ConsentPurpose

router = APIRouter(prefix="/consent", tags=["consent"])

_SAFE_CHANNEL_RE = re.compile(r"\A[a-z0-9][a-z0-9_\-]{0,31}\Z")


def _normalize_channel(value: str) -> str:
    cleaned = value.strip().lower()
    if not _SAFE_CHANNEL_RE.fullmatch(cleaned):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid channel",
        )
    return cleaned


@router.post("", response_model=ConsentResponse, status_code=status.HTTP_200_OK)
async def grant_consent(
    body: ConsentRequest,
    request: Request,
    response: Response,
    user_id: str = Depends(require_user_id),
    consent_service: ConsentService = Depends(get_consent_service),
    rate_limiter: RateLimiter | None = Depends(get_rate_limiter),
    settings: RateLimitSettings = Depends(get_settings),
) -> ConsentResponse:
    channel = _normalize_channel(body.channel)
    await enforce_rate_limit(
        request=request,
        rate_limiter=rate_limiter,
        settings=settings,
        session_id=f"user:{user_id}",
    )
    record = await consent_service.grant(
        user_id=user_id,
        purpose=body.purpose,
        channel=channel,
    )
    response.headers["Cache-Control"] = "no-store"
    return ConsentResponse(status="granted", purpose=record.purpose.value)


@router.delete("/{purpose}", response_model=ConsentResponse, status_code=status.HTTP_200_OK)
async def withdraw_consent(
    purpose: ConsentPurpose,
    request: Request,
    response: Response,
    user_id: str = Depends(require_user_id),
    consent_service: ConsentService = Depends(get_consent_service),
    rate_limiter: RateLimiter | None = Depends(get_rate_limiter),
    settings: RateLimitSettings = Depends(get_settings),
) -> ConsentResponse:
    await enforce_rate_limit(
        request=request,
        rate_limiter=rate_limiter,
        settings=settings,
        session_id=f"user:{user_id}",
    )
    await consent_service.withdraw(user_id=user_id, purpose=purpose)
    response.headers["Cache-Control"] = "no-store"
    return ConsentResponse(status="withdrawn", purpose=purpose.value)
