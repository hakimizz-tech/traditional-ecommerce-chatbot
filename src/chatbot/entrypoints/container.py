from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from chatbot.application.engine.action_registry import ActionRegistry
from chatbot.application.engine.flow_registry import FlowRegistry
from chatbot.config.settings import Settings, load_settings


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class UuidGenerator:
    def new_id(self, prefix: str = "") -> str:
        return f"{prefix}{uuid.uuid4().hex}"


@dataclass(frozen=True, slots=True)
class Container:
    settings: Settings
    clock: SystemClock
    id_gen: UuidGenerator
    flow_registry: FlowRegistry
    action_registry: ActionRegistry


def build_container(settings: Settings | None = None) -> Container:
    resolved = settings or load_settings()
    flow_registry = FlowRegistry.from_directory(
        flows_dir=Path(resolved.flows_dir),
        active_version=resolved.active_flow_version,
    )
    action_registry = ActionRegistry()
    return Container(
        settings=resolved,
        clock=SystemClock(),
        id_gen=UuidGenerator(),
        flow_registry=flow_registry,
        action_registry=action_registry,
    )
