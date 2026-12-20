from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from chatbot.domain.handoff import HandoffReason
from chatbot.domain.shipment import ShipmentStatus
from chatbot.domain.stock import StockBand


@dataclass(frozen=True, slots=True)
class ChatOpened:
    session_id: str
    flow_version: str
    locale: str
    channel: str
    occurred_at: datetime
    user_id: str | None = None
    event_type: str = "chat_opened"


@dataclass(frozen=True, slots=True)
class NodeViewed:
    session_id: str
    node_id: str
    flow_version: str
    occurred_at: datetime
    is_fallback: bool = False
    event_type: str = "node_viewed"


@dataclass(frozen=True, slots=True)
class ButtonClicked:
    session_id: str
    node_id: str
    payload: str
    flow_version: str
    occurred_at: datetime
    event_type: str = "button_clicked"


@dataclass(frozen=True, slots=True)
class FilterApplied:
    session_id: str
    filter_key: str
    filter_value: str
    result_count: int
    occurred_at: datetime
    event_type: str = "filter_applied"


@dataclass(frozen=True, slots=True)
class StockChecked:
    session_id: str
    sku: str
    band: StockBand
    source: str
    occurred_at: datetime
    variant: str | None = None
    event_type: str = "stock_checked"


@dataclass(frozen=True, slots=True)
class TrackingViewed:
    session_id: str
    order_id: str
    status: ShipmentStatus
    authenticated: bool
    occurred_at: datetime
    event_type: str = "tracking_viewed"


@dataclass(frozen=True, slots=True)
class FallbackTriggered:
    session_id: str
    node_id: str
    strike_count: int
    occurred_at: datetime
    escalated: bool = False
    event_type: str = "fallback_triggered"


@dataclass(frozen=True, slots=True)
class HandoffStarted:
    session_id: str
    ticket_id: str
    reason: HandoffReason
    business_hours: bool
    occurred_at: datetime
    event_type: str = "handoff_started"


@dataclass(frozen=True, slots=True)
class CsatSubmitted:
    session_id: str
    rating: int
    flow_version: str
    occurred_at: datetime
    event_type: str = "csat_submitted"


DomainEvent = (
    ChatOpened
    | NodeViewed
    | ButtonClicked
    | FilterApplied
    | StockChecked
    | TrackingViewed
    | FallbackTriggered
    | HandoffStarted
    | CsatSubmitted
)
