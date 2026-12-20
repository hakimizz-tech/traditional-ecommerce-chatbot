from __future__ import annotations

import hashlib
import re

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status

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
from chatbot.adapters.inbound.http.schemas.consent import (
    ConsentRecordResponse,
    PrivacyDeleteResponse,
    PrivacyExportResponse,
)
from chatbot.application.ports.rate_limiter import RateLimiter
from chatbot.application.services.consent_service import ConsentService
from chatbot.observability.logging import get_logger

router = APIRouter(prefix="/privacy", tags=["privacy"])

_logger = get_logger("chatbot.http.privacy")
_SINGLE_LINE_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")


def _user_ref(user_id: str) -> str:
    return hashlib.sha256(user_id.encode("utf-8")).hexdigest()[:12]


def _set_private_headers(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Pragma"] = "no-cache"


def _clean_session_header(raw: str | None) -> str | None:
    if raw is None:
        return None
    if _SINGLE_LINE_CTRL_RE.search(raw):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid X-Session-Id header",
        )
    cleaned = raw.strip()
    if len(cleaned) > 128:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid X-Session-Id header",
        )
    return cleaned or None


@router.get("/export", response_model=PrivacyExportResponse, status_code=status.HTTP_200_OK)
async def export_user_data(
    request: Request,
    response: Response,
    user_id: str = Depends(require_user_id),
    consent_service: ConsentService = Depends(get_consent_service),
    rate_limiter: RateLimiter | None = Depends(get_rate_limiter),
    settings: RateLimitSettings = Depends(get_settings),
) -> PrivacyExportResponse:
    await enforce_rate_limit(
        request=request,
        rate_limiter=rate_limiter,
        settings=settings,
        session_id=f"user:{user_id}",
    )
    records = await consent_service.list_for_user(user_id=user_id)
    _logger.info(
        "privacy.export_requested",
        extra={"fields": {"user_ref": _user_ref(user_id), "consent_count": len(records)}},
    )
    _set_private_headers(response)
    return PrivacyExportResponse(
        user_id=user_id,
        consents=[
            ConsentRecordResponse(
                purpose=r.purpose.value,
                granted_at=r.granted_at.isoformat(),
                withdrawn_at=r.withdrawn_at.isoformat() if r.withdrawn_at else None,
                policy_version=r.policy_version,
                channel=r.channel,
            )
            for r in records
        ],
    )


@router.delete("/data", response_model=PrivacyDeleteResponse, status_code=status.HTTP_200_OK)
async def delete_user_data(
    request: Request,
    response: Response,
    x_session_id: str | None = Header(default=None, alias="X-Session-Id"),
    user_id: str = Depends(require_user_id),
    consent_service: ConsentService = Depends(get_consent_service),
    rate_limiter: RateLimiter | None = Depends(get_rate_limiter),
    settings: RateLimitSettings = Depends(get_settings),
) -> PrivacyDeleteResponse:
    session_id = _clean_session_header(x_session_id)
    await enforce_rate_limit(
        request=request,
        rate_limiter=rate_limiter,
        settings=settings,
        session_id=f"user:{user_id}",
    )
    if session_id is not None:
        counts = await consent_service.delete_user_data(user_id=user_id, session_id=session_id)
    else:
        counts = await consent_service.delete_user_data(user_id=user_id)

    consents_deleted = max(0, int(counts.get("consents_deleted", 0)))
    restocks_deleted = max(0, int(counts.get("restocks_deleted", 0)))
    sessions_deleted = max(0, int(counts.get("sessions_deleted", 0)))
    _logger.info(
        "privacy.data_deleted",
        extra={
            "fields": {
                "user_ref": _user_ref(user_id),
                "consents_deleted": consents_deleted,
                "restocks_deleted": restocks_deleted,
                "sessions_deleted": sessions_deleted,
            }
        },
    )
    _set_private_headers(response)
    return PrivacyDeleteResponse(
        consents_deleted=consents_deleted,
        restocks_deleted=restocks_deleted,
        sessions_deleted=sessions_deleted,
    )
