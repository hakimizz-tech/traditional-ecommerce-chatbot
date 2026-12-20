from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Choice:
    label: str
    action: str
    priority: int = 1


@dataclass(frozen=True, slots=True)
class SemanticMessage:
    summary: str
    choices: tuple[Choice, ...] = ()
    locale: str = "en-KE"
    freshness_note: str | None = None
