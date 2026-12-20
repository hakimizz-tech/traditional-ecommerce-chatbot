from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class HandoffReason(StrEnum):
    USER_REQUESTED = "user_requested"
    INTEGRATION_UNAVAILABLE = "integration_unavailable"
    OTP_LOCKOUT = "otp_lockout"
    FALLBACK_EXHAUSTED = "fallback_exhausted"


@dataclass(frozen=True, slots=True)
class HandoffTicket:
    ticket_id: str
    session_id: str
    reason: HandoffReason
    status: str
    created_at: datetime
