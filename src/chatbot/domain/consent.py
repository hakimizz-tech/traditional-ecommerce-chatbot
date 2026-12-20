from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class ConsentPurpose(StrEnum):
    RESTOCK_ALERT = "restock_alert"
    DELIVERY_UPDATE = "delivery_update"


@dataclass(frozen=True, slots=True)
class ConsentRecord:
    user_id: str
    purpose: ConsentPurpose
    granted_at: datetime
    withdrawn_at: datetime | None
    policy_version: str
    channel: str
