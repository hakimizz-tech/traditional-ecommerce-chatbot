from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping

from chatbot.observability.logging import get_logger

_logger = get_logger("chatbot.metrics")


class StructuredLogMetrics:
    def increment(self, name: str, value: int = 1, tags: Mapping[str, str] | None = None) -> None:
        _logger.info(
            "metric.counter",
            extra={
                "fields": {
                    "metric_name": name,
                    "metric_type": "counter",
                    "value": value,
                    "tags": dict(tags) if tags else {},
                }
            },
        )

    def timing_ms(self, name: str, duration_ms: float, tags: Mapping[str, str] | None = None) -> None:
        _logger.info(
            "metric.timing_ms",
            extra={
                "fields": {
                    "metric_name": name,
                    "metric_type": "timing_ms",
                    "value": round(duration_ms, 2),
                    "tags": dict(tags) if tags else {},
                }
            },
        )


class InMemoryMetrics:
    def __init__(self) -> None:
        self.counters: dict[str, int] = defaultdict(int)
        self.timings: dict[str, list[float]] = defaultdict(list)

    def increment(self, name: str, value: int = 1, tags: Mapping[str, str] | None = None) -> None:
        key = self._key(name, tags)
        self.counters[key] += value

    def timing_ms(self, name: str, duration_ms: float, tags: Mapping[str, str] | None = None) -> None:
        key = self._key(name, tags)
        self.timings[key].append(duration_ms)

    @staticmethod
    def _key(name: str, tags: Mapping[str, str] | None) -> str:
        if not tags:
            return name
        tag_str = ",".join(f"{k}={v}" for k, v in sorted(tags.items()))
        return f"{name}[{tag_str}]"
