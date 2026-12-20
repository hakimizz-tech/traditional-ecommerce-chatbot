from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

_SINGLE_LINE_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_SAFE_EVENT_ID_RE = re.compile(r"\A[A-Za-z0-9._\-:]{1,128}\Z")


class WebhookAcceptedResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["accepted"] = "accepted"
    event_id: str = Field(min_length=1, max_length=128)

    @field_validator("event_id", mode="before")
    @classmethod
    def validate_event_id(cls, value: Any) -> Any:
        if not isinstance(value, str):
            return value
        if _SINGLE_LINE_CTRL_RE.search(value):
            raise ValueError("event_id must not contain control characters")
        cleaned = value.strip()
        if not _SAFE_EVENT_ID_RE.fullmatch(cleaned):
            raise ValueError("Invalid event_id")
        return cleaned
