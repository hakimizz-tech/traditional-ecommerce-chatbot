from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from chatbot.domain.consent import ConsentPurpose


class ConsentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    purpose: ConsentPurpose
    channel: str = Field(default="widget", max_length=32)


class ConsentResponse(BaseModel):
    status: str
    purpose: str


class ConsentRecordResponse(BaseModel):
    purpose: str
    granted_at: str
    withdrawn_at: str | None = None
    policy_version: str
    channel: str


class PrivacyExportResponse(BaseModel):
    user_id: str
    consents: list[ConsentRecordResponse]


class PrivacyDeleteResponse(BaseModel):
    consents_deleted: int
    restocks_deleted: int
