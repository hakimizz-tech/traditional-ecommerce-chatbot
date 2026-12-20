from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True, slots=True)
class AuthScope:
    guest_order_id: str | None = None
    otp_verified_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class Session:
    session_id: str
    user_id: str | None
    flow_version: str
    locale: str
    version: int
    current_node: str
    history: tuple[str, ...] = ()
    context: dict[str, Any] = field(default_factory=dict)
    auth_scope: AuthScope | None = None
    strike_count: int = 0
    retry_count: int = 0
    last_active: datetime | None = None
