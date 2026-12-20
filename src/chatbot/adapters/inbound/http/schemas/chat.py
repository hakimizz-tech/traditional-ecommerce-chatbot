from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

_SINGLE_LINE_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_MULTI_LINE_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SAFE_MESSAGE_ID_RE = re.compile(r"\A[A-Za-z0-9._\-]{1,128}\Z")
_SAFE_CHANNEL_RE = re.compile(r"\A[a-z0-9][a-z0-9_\-]{0,31}\Z")


class ChatEventRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1, max_length=128)
    message_id: str | None = Field(default=None, max_length=128)
    locale: str | None = Field(default=None, max_length=16)
    payload: str = Field(default="", max_length=256)
    text: str = Field(default="", max_length=1000)
    action_token: str | None = Field(default=None, max_length=256)
    channel: str = Field(default="widget", max_length=32)

    @field_validator("session_id", mode="before")
    @classmethod
    def validate_session_id(cls, value: Any) -> Any:
        if not isinstance(value, str):
            return value
        if _SINGLE_LINE_CTRL_RE.search(value):
            raise ValueError("session_id must not contain control characters")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("session_id must not be empty")
        return cleaned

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

    @field_validator("message_id", mode="before")
    @classmethod
    def validate_message_id(cls, value: Any) -> Any:
        if value is None or not isinstance(value, str):
            return value
        if _SINGLE_LINE_CTRL_RE.search(value):
            raise ValueError("message_id must not contain control characters")
        cleaned = value.strip()
        if not cleaned:
            return None
        if not _SAFE_MESSAGE_ID_RE.fullmatch(cleaned):
            raise ValueError("Invalid message_id")
        return cleaned

    @field_validator("locale", "action_token", mode="before")
    @classmethod
    def validate_optional_single_line(cls, value: Any) -> Any:
        if value is None or not isinstance(value, str):
            return value
        if _SINGLE_LINE_CTRL_RE.search(value):
            raise ValueError("Field must not contain control characters")
        cleaned = value.strip()
        return cleaned or None

    @field_validator("payload", mode="before")
    @classmethod
    def validate_payload(cls, value: Any) -> Any:
        if not isinstance(value, str):
            return value
        if _SINGLE_LINE_CTRL_RE.search(value):
            raise ValueError("payload must not contain control characters")
        return value.strip()

    @field_validator("text", mode="before")
    @classmethod
    def validate_text(cls, value: Any) -> Any:
        if not isinstance(value, str):
            return value
        if _MULTI_LINE_CTRL_RE.search(value):
            raise ValueError("text must not contain control characters")
        return value.strip()


class ChatChoiceResponse(BaseModel):
    label: str
    action: str
    priority: int = 1


class ChatMessageResponse(BaseModel):
    summary: str
    locale: str
    freshness_note: str | None = None
    choices: list[ChatChoiceResponse] = Field(default_factory=list)


class ChatEventResponse(BaseModel):
    session_id: str
    node_id: str
    flow_version: str
    escalated: bool = False
    message: ChatMessageResponse
