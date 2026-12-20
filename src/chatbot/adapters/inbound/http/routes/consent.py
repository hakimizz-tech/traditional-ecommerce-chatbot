from __future__ import annotations

from fastapi import APIRouter, Depends, status

from chatbot.adapters.inbound.http.deps import get_consent_service, require_user_id
from chatbot.adapters.inbound.http.schemas.consent import ConsentRequest, ConsentResponse
from chatbot.application.services.consent_service import ConsentService
from chatbot.domain.consent import ConsentPurpose

router = APIRouter(prefix="/consent", tags=["consent"])


@router.post("", response_model=ConsentResponse, status_code=status.HTTP_200_OK)
async def grant_consent(
    body: ConsentRequest,
    user_id: str = Depends(require_user_id),
    consent_service: ConsentService = Depends(get_consent_service),
) -> ConsentResponse:
    record = await consent_service.grant(
        user_id=user_id,
        purpose=body.purpose,
        channel=body.channel,
    )
    return ConsentResponse(status="granted", purpose=record.purpose.value)


@router.delete("/{purpose}", response_model=ConsentResponse, status_code=status.HTTP_200_OK)
async def withdraw_consent(
    purpose: ConsentPurpose,
    user_id: str = Depends(require_user_id),
    consent_service: ConsentService = Depends(get_consent_service),
) -> ConsentResponse:
    await consent_service.withdraw(user_id=user_id, purpose=purpose)
    return ConsentResponse(status="withdrawn", purpose=purpose.value)
