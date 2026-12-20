from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class ShipmentStatus(StrEnum):
    PROCESSING = "processing"
    SHIPPED = "shipped"
    OUT_FOR_DELIVERY = "out_for_delivery"
    DELIVERED = "delivered"
    EXCEPTION = "exception"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class Shipment:
    order_id: str
    tracking_number: str
    courier: str
    status: ShipmentStatus
    eta: str | None = None
    tracking_url: str | None = None
    updated_at: datetime | None = None
