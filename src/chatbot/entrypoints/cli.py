from __future__ import annotations

from pathlib import Path

import typer

from chatbot.application.engine.flow_loader import FlowValidationError, load_flow_version
from chatbot.application.engine.transitions import validate_graph_transitions
from chatbot.config.settings import load_settings

cli = typer.Typer(name="chatbot", help="CLI utilities for ecommerce-chatbot.")
flows_cli = typer.Typer(name="flows", help="Validate and inspect conversation flows.")
cli.add_typer(flows_cli, name="flows")


@flows_cli.command("validate")
def validate_flows(
    flows_dir: Path = typer.Option(Path("flows"), help="Path to flows root directory."),
    version: str | None = typer.Option(None, help="Flow version to validate (defaults to ACTIVE_FLOW_VERSION)."),
) -> None:
    target_version = version or load_settings().active_flow_version
    try:
        graph = load_flow_version(flows_dir=flows_dir, flow_version=target_version)
        validate_graph_transitions(graph)
    except FlowValidationError as exc:
        typer.echo(f"Flow validation failed: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    typer.echo(
        f"OK: validated flow version {graph.flow_version} "
        f"({len(graph.nodes)} nodes, locales={sorted(graph.i18n.keys())})"
    )


def main() -> None:
    cli()


if __name__ == "__main__":
    main()
