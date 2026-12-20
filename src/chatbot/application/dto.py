from __future__ import annotations

from dataclasses import dataclass

from chatbot.domain.consent import ConsentPurpose
from chatbot.domain.handoff import HandoffReason
from chatbot.domain.message import SemanticMessage


@dataclass(frozen=True, slots=True)
class ChatEventCommand:
    session_id: str
    message_id: str | None = None
    user_id: str | None = None
    locale: str | None = None
    payload: str = ""
    text: str = ""
    action_token: str | None = None
    channel: str = "widget"


@dataclass(frozen=True, slots=True)
class ChatEventResult:
    session_id: str
    node_id: str
    flow_version: str
    message: SemanticMessage
    escalated: bool = False


@dataclass(frozen=True, slots=True)
class ConsentCommand:
    user_id: str
    purpose: ConsentPurpose
    channel: str = "widget"


@dataclass(frozen=True, slots=True)
class RestockSubscribeCommand:
    user_id: str
    sku: str
    variant: str | None = None
    channel: str = "widget"


@dataclass(frozen=True, slots=True)
class HandoffCommand:
    session_id: str
    reason: HandoffReason
    transcript: str
    idempotency_key: str
