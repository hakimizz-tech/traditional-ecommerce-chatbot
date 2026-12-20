from __future__ import annotations

from fastapi import APIRouter, Depends, status

from chatbot.adapters.inbound.http.deps import get_consent_service, require_user_id
from chatbot.adapters.inbound.http.schemas.consent import (
    ConsentRecordResponse,
    PrivacyDeleteResponse,
    PrivacyExportResponse,
)
from chatbot.application.services.consent_service import ConsentService

router = APIRouter(prefix="/privacy", tags=["privacy"])


@router.get("/export", response_model=PrivacyExportResponse, status_code=status.HTTP_200_OK)
async def export_user_data(
    user_id: str = Depends(require_user_id),
    consent_service: ConsentService = Depends(get_consent_service),
) -> PrivacyExportResponse:
    records = await consent_service.list_for_user(user_id=user_id)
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
    user_id: str = Depends(require_user_id),
    consent_service: ConsentService = Depends(get_consent_service),
) -> PrivacyDeleteResponse:
    counts = await consent_service.delete_user_data(user_id=user_id)
    return PrivacyDeleteResponse(
        consents_deleted=counts.get("consents_deleted", 0),
        restocks_deleted=counts.get("restocks_deleted", 0),
    )
