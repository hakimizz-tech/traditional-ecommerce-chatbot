from __future__ import annotations

from pathlib import Path

import typer
import yaml

from chatbot.application.engine.flow_loader import FlowValidationError, load_flow_version
from chatbot.application.engine.transitions import validate_graph_transitions
from chatbot.config.settings import load_settings

flows_app = typer.Typer(name="flows", help="Validate and inspect conversation flows.")


@flows_app.command("list")
def list_flow_versions(
    flows_dir: Path = typer.Option(Path("flows"), help="Path to flows root directory."),
) -> None:
    if not flows_dir.is_dir():
        typer.echo(f"Flows directory not found: {flows_dir}", err=True)
        raise typer.Exit(code=1)

    versions = sorted(
        path.name[1:]
        for path in flows_dir.iterdir()
        if path.is_dir() and path.name.startswith("v")
    )
    if not versions:
        typer.echo("No flow versions found.")
        return

    for ver in versions:
        typer.echo(ver)


@flows_app.command("validate")
def validate_flows(
    flows_dir: Path = typer.Option(Path("flows"), help="Path to flows root directory."),
    version: str | None = typer.Option(
        None,
        help="Flow version to validate (defaults to ACTIVE_FLOW_VERSION).",
    ),
) -> None:
    target_version = version or load_settings().active_flow_version
    try:
        graph = load_flow_version(flows_dir=flows_dir, flow_version=target_version)
        validate_graph_transitions(graph)
    except FlowValidationError as exc:
        typer.echo(f"Flow validation failed: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    playthrough_count = 0
    playthrough_dir = flows_dir / "playthroughs"
    if playthrough_dir.is_dir():
        for path in sorted(playthrough_dir.glob("*.yaml")):
            raw = yaml.safe_load(path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                typer.echo(f"Playthrough must be a YAML mapping: {path.name}", err=True)
                raise typer.Exit(code=1)
            if str(raw.get("flow_version", "")) != target_version:
                continue
            for step in raw.get("steps", []):
                if isinstance(step, dict) and "expect_node" in step:
                    expected_node = str(step["expect_node"])
                    if expected_node not in graph.nodes:
                        typer.echo(
                            f"Playthrough {path.name} references unknown node '{expected_node}'",
                            err=True,
                        )
                        raise typer.Exit(code=1)
            playthrough_count += 1

    typer.echo(
        f"OK: validated flow version {graph.flow_version} "
        f"({len(graph.nodes)} nodes, locales={sorted(graph.i18n.keys())}, "
        f"playthroughs={playthrough_count})"
    )
