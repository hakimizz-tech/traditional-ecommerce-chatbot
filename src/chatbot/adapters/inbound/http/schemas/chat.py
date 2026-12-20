from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class ChatEventRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1, max_length=128)
    message_id: str | None = Field(default=None, max_length=128)
    locale: str | None = Field(default=None, max_length=16)
    payload: str = Field(default="", max_length=256)
    text: str = Field(default="", max_length=1000)
    action_token: str | None = Field(default=None, max_length=256)
    channel: str = Field(default="widget", max_length=32)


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
