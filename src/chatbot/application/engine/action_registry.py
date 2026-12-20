from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from chatbot.application.engine.context import ContextSnapshot

ActionHandler = Callable[[ContextSnapshot, Mapping[str, Any]], Awaitable["ActionResult"]]


@dataclass(frozen=True, slots=True)
class ActionResult:
    outcome: str
    context_updates: dict[str, Any] = field(default_factory=dict)
    data: dict[str, Any] = field(default_factory=dict)


class ActionRegistry:
    def __init__(self) -> None:
        self._handlers: dict[str, ActionHandler] = {}

    def register(self, name: str, handler: ActionHandler) -> None:
        if not name.strip():
            raise ValueError("Action name must not be empty")
        self._handlers[name] = handler

    def has(self, name: str) -> bool:
        return name in self._handlers

    def get(self, name: str) -> ActionHandler:
        handler = self._handlers.get(name)
        if handler is None:
            raise KeyError(f"No handler registered for action '{name}'")
        return handler

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._handlers.keys()))
