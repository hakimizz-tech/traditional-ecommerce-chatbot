from __future__ import annotations

import asyncio
import json
import os
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import typer

from chatbot.application.ports.transcript_repo import TranscriptRepository

retention_app = typer.Typer(name="retention", help="Data retention purge commands.")

RepoFactory = Callable[[], AbstractAsyncContextManager[TranscriptRepository]]
_DEFAULT_RETENTION_DAYS = 90


@dataclass(frozen=True, slots=True)
class RetentionCliContext:
    transcript_repo: TranscriptRepository | None = None
    transcript_repo_factory: RepoFactory | None = None


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _default_retention_days() -> int:
    raw = os.getenv("RETENTION_DAYS", "").strip()
    if not raw:
        return _DEFAULT_RETENTION_DAYS
    try:
        parsed = int(raw)
    except ValueError as exc:
        raise ValueError("Environment variable RETENTION_DAYS must be an integer") from exc
    if parsed < 1:
        raise ValueError("Environment variable RETENTION_DAYS must be at least 1")
    return parsed


@asynccontextmanager
async def _borrow_repo(obj: Any) -> AsyncIterator[TranscriptRepository | None]:
    if isinstance(obj, RetentionCliContext):
        if obj.transcript_repo_factory is not None:
            async with obj.transcript_repo_factory() as repo:
                yield repo
            return
        yield obj.transcript_repo
        return

    if isinstance(obj, Mapping):
        factory = obj.get("transcript_repo_factory")
        if callable(factory):
            async with cast(RepoFactory, factory)() as repo:
                yield repo
            return
        yield cast(TranscriptRepository | None, obj.get("transcript_repo"))
        return

    factory = getattr(obj, "transcript_repo_factory", None)
    if callable(factory):
        async with cast(RepoFactory, factory)() as repo:
            yield repo
        return

    repo = getattr(obj, "transcript_repo", None)
    if repo is not None and callable(getattr(repo, "purge_before", None)):
        yield cast(TranscriptRepository, repo)
        return

    if obj is not None and callable(getattr(obj, "purge_before", None)):
        yield cast(TranscriptRepository, obj)
        return

    yield None


async def run_retention_purge(
    transcript_repo: TranscriptRepository,
    retention_days: int = _DEFAULT_RETENTION_DAYS,
    dry_run: bool = True,
    now: datetime | None = None,
) -> int:
    if retention_days < 1:
        raise ValueError("retention_days must be at least 1")
    reference_time = _ensure_utc(now) if now is not None else datetime.now(UTC)
    cutoff = reference_time - timedelta(days=retention_days)
    return await transcript_repo.purge_before(cutoff=cutoff, dry_run=dry_run)


async def _execute_purge_command(
    obj: Any,
    retention_days: int,
    dry_run: bool,
) -> tuple[datetime, int]:
    now = datetime.now(UTC)
    cutoff = now - timedelta(days=retention_days)
    async with _borrow_repo(obj) as repo:
        if repo is None:
            raise LookupError("Transcript repository is not configured")
        count = await run_retention_purge(
            transcript_repo=repo,
            retention_days=retention_days,
            dry_run=dry_run,
            now=now,
        )
    return cutoff, count


@retention_app.command("purge")
def purge_command(
    ctx: typer.Context,
    days: int | None = typer.Option(
        None,
        min=1,
        help="Delete redacted transcripts older than N days (defaults to RETENTION_DAYS or 90).",
    ),
    execute: bool = typer.Option(
        False,
        help="Apply deletions (default runs in dry-run mode).",
    ),
    json_output: bool = typer.Option(
        False,
        "--json",
        help="Emit machine-readable JSON output.",
    ),
) -> None:
    try:
        retention_days = days if days is not None else _default_retention_days()
    except ValueError as exc:
        typer.echo(f"Invalid retention configuration: {exc}", err=True)
        raise typer.Exit(code=2) from exc

    dry_run = not execute
    mode = "dry-run" if dry_run else "execute"
    try:
        cutoff, count = asyncio.run(
            _execute_purge_command(
                obj=ctx.obj,
                retention_days=retention_days,
                dry_run=dry_run,
            )
        )
    except LookupError:
        cutoff_str = (datetime.now(UTC) - timedelta(days=retention_days)).isoformat()
        typer.echo(
            f"Transcript repository is not wired for standalone CLI execution "
            f"(mode={mode}, cutoff={cutoff_str}). Bind RetentionCliContext in entrypoints/cli.py.",
            err=True,
        )
        raise typer.Exit(code=1) from None
    except (RuntimeError, ValueError) as exc:
        detail = str(exc) if "://" not in str(exc) else "Check configuration and connectivity."
        typer.echo(f"Retention purge failed ({type(exc).__name__}): {detail}", err=True)
        raise typer.Exit(code=1) from exc
    except Exception as exc:
        typer.echo(f"Retention purge failed ({type(exc).__name__}).", err=True)
        raise typer.Exit(code=1) from exc

    if json_output:
        typer.echo(
            json.dumps(
                {
                    "mode": mode,
                    "retention_days": retention_days,
                    "cutoff": cutoff.isoformat(),
                    "affected_rows": count,
                }
            )
        )
        return

    action_label = "Would delete" if dry_run else "Deleted"
    typer.echo(
        f"OK ({mode}): {action_label} {count} transcript row(s) older than "
        f"{retention_days} day(s) (cutoff={cutoff.isoformat()})."
    )
