from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class OrderSummary:
    order_id: str
    status: str
    created_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class Order:
    order_id: str
    owner_id: str
    status: str
    tracking_number: str | None = None
    created_at: datetime | None = None
