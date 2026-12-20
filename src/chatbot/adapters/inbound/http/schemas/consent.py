from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from chatbot.domain.consent import ConsentPurpose

_SINGLE_LINE_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_SAFE_CHANNEL_RE = re.compile(r"\A[a-z0-9][a-z0-9_\-]{0,31}\Z")


class ConsentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    purpose: ConsentPurpose
    channel: str = Field(default="widget", max_length=32)

    @field_validator("channel", mode="before")
    @classmethod
    def validate_channel(cls, value: Any) -> Any:
        if not isinstance(value, str):
            return value
        if _SINGLE_LINE_CTRL_RE.search(value):
            raise ValueError("channel must not contain control characters")
        cleaned = value.strip().lower()
        if not cleaned:
            raise ValueError("channel must not be empty")
        if not _SAFE_CHANNEL_RE.fullmatch(cleaned):
            raise ValueError("Invalid channel")
        return cleaned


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
    consents_deleted: int = Field(ge=0)
    restocks_deleted: int = Field(ge=0)
    sessions_deleted: int = Field(default=0, ge=0)
