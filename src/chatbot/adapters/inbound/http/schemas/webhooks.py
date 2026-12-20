from __future__ import annotations

from pydantic import BaseModel


class WebhookAcceptedResponse(BaseModel):
    status: str
    event_id: str
