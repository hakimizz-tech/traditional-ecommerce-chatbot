from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol


class MetricsPort(Protocol):
    def increment(self, name: str, value: int = 1, tags: Mapping[str, str] | None = None) -> None: ...

    def timing_ms(self, name: str, duration_ms: float, tags: Mapping[str, str] | None = None) -> None: ...
