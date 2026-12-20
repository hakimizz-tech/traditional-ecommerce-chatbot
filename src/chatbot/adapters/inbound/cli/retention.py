from __future__ import annotations

from datetime import UTC, datetime, timedelta

import typer

from chatbot.application.ports.transcript_repo import TranscriptRepository

retention_app = typer.Typer(name="retention", help="Data retention purge commands.")


async def run_retention_purge(
    transcript_repo: TranscriptRepository,
    retention_days: int = 90,
    dry_run: bool = True,
    now: datetime | None = None,
) -> int:
    if retention_days < 1:
        raise ValueError("retention_days must be at least 1")
    reference_time = now or datetime.now(UTC)
    cutoff = reference_time - timedelta(days=retention_days)
    return await transcript_repo.purge_before(cutoff=cutoff, dry_run=dry_run)


@retention_app.command("purge")
def purge_command(
    days: int = typer.Option(90, min=1, help="Delete redacted transcripts older than N days."),
    execute: bool = typer.Option(False, help="Apply deletions (default runs in dry-run mode)."),
) -> None:
    mode = "execute" if execute else "dry-run"
    cutoff = (datetime.now(UTC) - timedelta(days=days)).isoformat()
    typer.echo(
        f"Transcript repository is not wired for standalone CLI execution "
        f"(mode={mode}, cutoff={cutoff}). Invoke run_retention_purge from entrypoints/cli.py.",
        err=True,
    )
    raise typer.Exit(code=1)
