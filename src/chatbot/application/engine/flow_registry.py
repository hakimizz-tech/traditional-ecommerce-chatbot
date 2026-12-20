from __future__ import annotations

from pathlib import Path

from chatbot.application.engine.flow_loader import FlowGraph, FlowValidationError, load_flow_version


class FlowRegistry:
    def __init__(
        self,
        flows_dir: Path,
        active_version: str,
        retained_versions: tuple[str, ...] = (),
    ) -> None:
        self._flows_dir = flows_dir
        self._active_version = active_version
        self._graphs: dict[str, FlowGraph] = {}

        versions_to_load = (active_version, *retained_versions)
        for version in dict.fromkeys(versions_to_load):
            self._graphs[version] = load_flow_version(flows_dir, version)

    @property
    def active_version(self) -> str:
        return self._active_version

    @property
    def loaded_versions(self) -> tuple[str, ...]:
        return tuple(self._graphs.keys())

    def get_active(self) -> FlowGraph:
        return self._graphs[self._active_version]

    def get(self, flow_version: str | None = None) -> FlowGraph:
        if flow_version and flow_version in self._graphs:
            return self._graphs[flow_version]
        return self._graphs[self._active_version]

    def has_version(self, flow_version: str) -> bool:
        return flow_version in self._graphs

    def reload_version(self, flow_version: str) -> FlowGraph:
        graph = load_flow_version(self._flows_dir, flow_version)
        self._graphs[flow_version] = graph
        return graph

    @classmethod
    def from_directory(cls, flows_dir: Path, active_version: str) -> FlowRegistry:
        if not flows_dir.is_dir():
            raise FlowValidationError(f"Flows directory not found: {flows_dir}")
        discovered = sorted(
            path.name[1:]
            for path in flows_dir.iterdir()
            if path.is_dir() and path.name.startswith("v")
        )
        if active_version not in discovered:
            raise FlowValidationError(
                f"Active flow version '{active_version}' not found under {flows_dir}"
            )
        retained = tuple(v for v in discovered if v != active_version)
        return cls(flows_dir=flows_dir, active_version=active_version, retained_versions=retained)
