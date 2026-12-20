from __future__ import annotations

import time
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Deadline:
    started_at: float
    expires_at: float

    @classmethod
    def from_ms(cls, budget_ms: int | float) -> Deadline:
        now = time.monotonic()
        return cls(started_at=now, expires_at=now + (max(0.0, float(budget_ms)) / 1000.0))

    def expired(self) -> bool:
        return time.monotonic() >= self.expires_at

    def remaining_seconds(self) -> float:
        return max(0.0, self.expires_at - time.monotonic())

    def remaining_ms(self) -> float:
        return self.remaining_seconds() * 1000.0

    def elapsed_ms(self) -> float:
        return max(0.0, (time.monotonic() - self.started_at) * 1000.0)

    def capped_timeout_seconds(self, default_timeout_ms: int | float) -> float:
        cap = max(0.0, float(default_timeout_ms) / 1000.0)
        return min(cap, self.remaining_seconds())
