from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class RestockSubscription:
    sub_id: str
    user_id: str
    sku: str
    variant: str | None
    channel: str
    created_at: datetime
    notified_at: datetime | None = None
