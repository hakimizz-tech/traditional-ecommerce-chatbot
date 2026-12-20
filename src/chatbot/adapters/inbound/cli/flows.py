from __future__ import annotations

import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import typer
import yaml

from chatbot.application.engine.flow_loader import FlowGraph, FlowValidationError, load_flow_version
from chatbot.application.engine.transitions import validate_graph_transitions

flows_app = typer.Typer(name="flows", help="Validate and inspect conversation flows.")

_VERSION_DIR_RE = re.compile(r"^v\d")
_MAX_BUTTON_LABEL_LEN = 20
_DEFAULT_FLOW_VERSION = "2026.12.1"


def _default_flows_dir() -> Path:
    return Path(os.getenv("FLOWS_DIR", "flows").strip() or "flows")


def _default_flow_version() -> str:
    return os.getenv("ACTIVE_FLOW_VERSION", _DEFAULT_FLOW_VERSION).strip() or _DEFAULT_FLOW_VERSION


def _discover_versions(flows_dir: Path) -> list[str]:
    if not flows_dir.is_dir():
        return []
    return sorted(
        path.name[1:]
        for path in flows_dir.iterdir()
        if path.is_dir() and _VERSION_DIR_RE.match(path.name)
    )


def _bundle_has_key(bundle: Any, key: str) -> bool:
    if isinstance(bundle, Mapping):
        return key in bundle
    has_fn = getattr(bundle, "has", None)
    if callable(has_fn):
        return bool(has_fn(key))
    messages = getattr(bundle, "messages", None)
    if isinstance(messages, Mapping):
        return key in messages
    return True


def _validate_graph_integrity(graph: FlowGraph) -> list[str]:
    errors: list[str] = []
    if graph.entry_node not in graph.nodes:
        errors.append(f"Entry node '{graph.entry_node}' not found in graph nodes")

    locales = sorted(graph.i18n.keys())
    if not locales:
        errors.append(f"No i18n bundles loaded for flow version {graph.flow_version}")
        return errors

    for node_id in sorted(graph.nodes):
        node = graph.get_node(node_id)
        for locale in locales:
            bundle = graph.i18n[locale]
            if node.message_key and not _bundle_has_key(bundle, node.message_key):
                errors.append(
                    f"Missing message_key '{node.message_key}' "
                    f"(node={node_id}, locale={locale})"
                )
            for btn in node.buttons:
                if not btn.label_key:
                    errors.append(f"Empty button label_key (node={node_id})")
                    continue
                if not _bundle_has_key(bundle, btn.label_key):
                    errors.append(
                        f"Missing button label_key '{btn.label_key}' "
                        f"(node={node_id}, locale={locale})"
                    )
                    continue
                try:
                    label = graph.get_copy(btn.label_key, locale)
                except (KeyError, ValueError) as exc:
                    errors.append(
                        f"Cannot resolve button label_key '{btn.label_key}' "
                        f"(node={node_id}, locale={locale}): {exc}"
                    )
                    continue
                if len(label) > _MAX_BUTTON_LABEL_LEN:
                    errors.append(
                        f"Button label '{label}' (node={node_id}, key={btn.label_key}, "
                        f"locale={locale}) exceeds {_MAX_BUTTON_LABEL_LEN} chars"
                    )
    return errors


def _validate_playthroughs(flows_dir: Path, graph: FlowGraph) -> tuple[int, list[str]]:
    playthrough_dir = flows_dir / "playthroughs"
    if not playthrough_dir.is_dir():
        return 0, []

    errors: list[str] = []
    matched = 0
    for path in sorted(playthrough_dir.glob("*.yaml")):
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError) as exc:
            errors.append(f"Playthrough {path.name} could not be parsed: {exc}")
            continue

        if not isinstance(raw, dict):
            errors.append(f"Playthrough must be a YAML mapping: {path.name}")
            continue

        if str(raw.get("flow_version", "")) != graph.flow_version:
            continue

        raw_steps = raw.get("steps", [])
        if not isinstance(raw_steps, list):
            errors.append(f"Playthrough {path.name} field 'steps' must be a list")
            continue

        for idx, step in enumerate(raw_steps):
            if not isinstance(step, dict):
                errors.append(f"Playthrough {path.name} step {idx} must be a mapping")
                continue
            if "expect_node" in step:
                expected_node = str(step["expect_node"])
                if expected_node not in graph.nodes:
                    errors.append(
                        f"Playthrough {path.name} step {idx} references "
                        f"unknown node '{expected_node}'"
                    )
        matched += 1

    return matched, errors


def _validate_single_version(flows_dir: Path, target_version: str) -> str:
    try:
        graph = load_flow_version(flows_dir=flows_dir, flow_version=target_version)
        validate_graph_transitions(graph)
    except (FlowValidationError, OSError, yaml.YAMLError, ValueError) as exc:
        raise ValueError(f"v{target_version}: {exc}") from exc

    errors = _validate_graph_integrity(graph)
    playthrough_count, playthrough_errors = _validate_playthroughs(flows_dir, graph)
    errors.extend(playthrough_errors)
    if errors:
        joined = "\n  - ".join(errors)
        raise ValueError(f"v{graph.flow_version}:\n  - {joined}")

    return (
        f"OK: validated flow version {graph.flow_version} "
        f"({len(graph.nodes)} nodes, locales={sorted(graph.i18n.keys())}, "
        f"playthroughs={playthrough_count})"
    )


@flows_app.command("list")
def list_flow_versions(
    flows_dir: Path | None = typer.Option(
        None,
        help="Path to flows root directory (defaults to FLOWS_DIR or 'flows').",
    ),
) -> None:
    resolved_dir = flows_dir if flows_dir is not None else _default_flows_dir()
    if not resolved_dir.is_dir():
        typer.echo(f"Flows directory not found: {resolved_dir}", err=True)
        raise typer.Exit(code=1)

    versions = _discover_versions(resolved_dir)
    if not versions:
        typer.echo("No flow versions found.")
        return

    for ver in versions:
        typer.echo(ver)


@flows_app.command("validate")
def validate_flows(
    flows_dir: Path | None = typer.Option(
        None,
        help="Path to flows root directory (defaults to FLOWS_DIR or 'flows').",
    ),
    version: str | None = typer.Option(
        None,
        help="Flow version to validate (defaults to ACTIVE_FLOW_VERSION).",
    ),
    validate_all: bool = typer.Option(
        False,
        "--all",
        help="Validate all discovered flow versions under flows_dir.",
    ),
) -> None:
    if validate_all and version is not None:
        typer.echo("Options --all and --version cannot be used together.", err=True)
        raise typer.Exit(code=2)

    resolved_dir = flows_dir if flows_dir is not None else _default_flows_dir()
    if validate_all:
        targets = _discover_versions(resolved_dir)
        if not targets:
            typer.echo(f"No flow versions found in: {resolved_dir}", err=True)
            raise typer.Exit(code=1)
    else:
        targets = [
            version.strip() if version and version.strip() else _default_flow_version()
        ]

    failed = False
    for target in targets:
        try:
            summary = _validate_single_version(resolved_dir, target)
        except ValueError as exc:
            typer.echo(f"Flow validation failed: {exc}", err=True)
            failed = True
            continue
        typer.echo(summary)

    if failed:
        raise typer.Exit(code=1)
