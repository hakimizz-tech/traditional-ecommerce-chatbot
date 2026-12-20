from __future__ import annotations

import asyncio
import inspect
import json
import os
import re
import sys
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol, cast

import typer

from chatbot.domain.errors import IntegrationUnavailable
from chatbot.domain.shipment import Shipment

courier_app = typer.Typer(name="courier", help="Courier reconciliation commands.")

_DEFAULT_RECONCILE_LIMIT = 100
_DEFAULT_CONCURRENCY = 5
_MAX_TRACKING_NUMBER_LEN = 128
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")

ReconcileOutcome = Literal["reconciled", "not_found", "failed"]


class CourierReconciler(Protocol):
    async def reconcile_tracking(self, tracking_number: str) -> Shipment | None: ...


ServiceFactory = Callable[[], AbstractAsyncContextManager[CourierReconciler]]
TrackingNumbersProvider = Callable[[], Sequence[str] | Awaitable[Sequence[str]]]


@dataclass(frozen=True, slots=True)
class CourierCliContext:
    courier_sync_service: CourierReconciler | None = None
    courier_sync_service_factory: ServiceFactory | None = None
    tracking_numbers_provider: TrackingNumbersProvider | None = None


@dataclass(frozen=True, slots=True)
class ReconcileItemResult:
    tracking_number: str
    outcome: ReconcileOutcome
    order_id: str | None = None
    courier: str | None = None
    status: str | None = None
    eta: str | None = None
    updated_at: str | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "tracking_number": self.tracking_number,
            "outcome": self.outcome,
            "order_id": self.order_id,
            "courier": self.courier,
            "status": self.status,
            "eta": self.eta,
            "updated_at": self.updated_at,
            "error": self.error,
        }


@dataclass(frozen=True, slots=True)
class ReconcileSummary:
    items: tuple[ReconcileItemResult, ...]
    reconciled: int
    not_found: int
    failed: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "total": len(self.items),
            "reconciled": self.reconciled,
            "not_found": self.not_found,
            "failed": self.failed,
            "items": [item.to_dict() for item in self.items],
        }


class _MissingTrackingSourceError(ValueError):
    pass


def _read_int_env(name: str, default: int, minimum: int, maximum: int | None = None) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        parsed = int(raw)
    except ValueError as exc:
        raise ValueError(f"Environment variable {name} must be an integer") from exc
    if parsed < minimum:
        raise ValueError(f"Environment variable {name} must be at least {minimum}")
    if maximum is not None and parsed > maximum:
        raise ValueError(f"Environment variable {name} must be at most {maximum}")
    return parsed


def _read_tracking_file(path: Path) -> list[str]:
    if str(path) == "-":
        raw = sys.stdin.read()
    else:
        raw = path.read_text(encoding="utf-8")

    stripped = raw.strip()
    if not stripped:
        return []
    if stripped.startswith("["):
        parsed = json.loads(stripped)
        if not isinstance(parsed, list) or not all(isinstance(item, str) for item in parsed):
            raise ValueError(f"Tracking file JSON must be a list of strings: {path}")
        return list(parsed)
    return [
        cleaned
        for line in raw.splitlines()
        if (cleaned := line.strip()) and not cleaned.startswith("#")
    ]


def _normalize_tracking_numbers(raw_items: Sequence[str], limit: int) -> list[str]:
    normalized: list[str] = []
    seen: set[str] = set()
    for item in raw_items:
        cleaned = item.strip()
        if not cleaned:
            continue
        if len(cleaned) > _MAX_TRACKING_NUMBER_LEN or _CONTROL_CHAR_RE.search(cleaned):
            raise ValueError(
                f"Tracking number contains invalid characters or exceeds {_MAX_TRACKING_NUMBER_LEN} chars"
            )
        if cleaned in seen:
            continue
        seen.add(cleaned)
        normalized.append(cleaned)
        if len(normalized) >= limit:
            break
    return normalized


@asynccontextmanager
async def _borrow_context(
    obj: Any,
) -> AsyncIterator[tuple[CourierReconciler | None, TrackingNumbersProvider | None]]:
    if isinstance(obj, CourierCliContext):
        provider = obj.tracking_numbers_provider
        if obj.courier_sync_service_factory is not None:
            async with obj.courier_sync_service_factory() as service:
                yield service, provider
            return
        yield obj.courier_sync_service, provider
        return

    if isinstance(obj, Mapping):
        raw_provider = obj.get("tracking_numbers_provider")
        provider = cast(TrackingNumbersProvider, raw_provider) if callable(raw_provider) else None
        factory = obj.get("courier_sync_service_factory")
        if callable(factory):
            async with cast(ServiceFactory, factory)() as service:
                yield service, provider
            return
        yield cast(CourierReconciler | None, obj.get("courier_sync_service")), provider
        return

    raw_provider = getattr(obj, "tracking_numbers_provider", None)
    provider = cast(TrackingNumbersProvider, raw_provider) if callable(raw_provider) else None
    factory = getattr(obj, "courier_sync_service_factory", None)
    if callable(factory):
        async with cast(ServiceFactory, factory)() as service:
            yield service, provider
        return

    service = getattr(obj, "courier_sync_service", None)
    if service is not None and callable(getattr(service, "reconcile_tracking", None)):
        yield cast(CourierReconciler, service), provider
        return

    if obj is not None and callable(getattr(obj, "reconcile_tracking", None)):
        yield cast(CourierReconciler, obj), provider
        return

    yield None, provider


async def run_courier_reconcile(
    courier_sync_service: CourierReconciler,
    tracking_numbers: Sequence[str],
    limit: int = _DEFAULT_RECONCILE_LIMIT,
    concurrency: int = _DEFAULT_CONCURRENCY,
) -> ReconcileSummary:
    if limit < 1:
        raise ValueError("limit must be at least 1")
    if concurrency < 1:
        raise ValueError("concurrency must be at least 1")

    targets = _normalize_tracking_numbers(tracking_numbers, limit=limit)
    if not targets:
        return ReconcileSummary(items=(), reconciled=0, not_found=0, failed=0)

    semaphore = asyncio.Semaphore(concurrency)

    async def _reconcile_one(tracking_number: str) -> ReconcileItemResult:
        async with semaphore:
            try:
                shipment = await courier_sync_service.reconcile_tracking(tracking_number)
            except IntegrationUnavailable:
                return ReconcileItemResult(
                    tracking_number=tracking_number,
                    outcome="failed",
                    error="integration_unavailable",
                )
            except Exception as exc:
                return ReconcileItemResult(
                    tracking_number=tracking_number,
                    outcome="failed",
                    error=type(exc).__name__,
                )
            if shipment is None:
                return ReconcileItemResult(
                    tracking_number=tracking_number,
                    outcome="not_found",
                )
            return ReconcileItemResult(
                tracking_number=tracking_number,
                outcome="reconciled",
                order_id=shipment.order_id,
                courier=shipment.courier,
                status=shipment.status.value,
                eta=shipment.eta,
                updated_at=shipment.updated_at.isoformat() if shipment.updated_at else None,
            )

    items = tuple(await asyncio.gather(*(_reconcile_one(tn) for tn in targets)))
    reconciled = sum(1 for item in items if item.outcome == "reconciled")
    not_found = sum(1 for item in items if item.outcome == "not_found")
    failed = sum(1 for item in items if item.outcome == "failed")
    return ReconcileSummary(
        items=items,
        reconciled=reconciled,
        not_found=not_found,
        failed=failed,
    )


async def _execute_reconcile_command(
    obj: Any,
    explicit_tracking_numbers: Sequence[str],
    limit: int,
    concurrency: int,
) -> ReconcileSummary:
    async with _borrow_context(obj) as (service, provider):
        if service is None:
            raise LookupError("Courier sync service is not configured")

        if explicit_tracking_numbers:
            source_numbers = explicit_tracking_numbers
        elif provider is not None:
            provided = provider()
            resolved = await provided if inspect.isawaitable(provided) else provided
            source_numbers = resolved
        else:
            raise _MissingTrackingSourceError(
                "No tracking numbers provided. Pass --tracking-number, --tracking-file, "
                "or bind tracking_numbers_provider in CourierCliContext."
            )

        return await run_courier_reconcile(
            courier_sync_service=service,
            tracking_numbers=source_numbers,
            limit=limit,
            concurrency=concurrency,
        )


@courier_app.command("reconcile")
def reconcile_command(
    ctx: typer.Context,
    tracking_number: list[str] | None = typer.Option(
        None,
        "--tracking-number",
        "-t",
        help="Tracking number to reconcile (repeatable).",
    ),
    tracking_file: Path | None = typer.Option(
        None,
        "--tracking-file",
        "-f",
        help="Path to newline-delimited or JSON array file of tracking numbers (use '-' for stdin).",
    ),
    limit: int | None = typer.Option(
        None,
        min=1,
        help="Maximum unique tracking numbers to reconcile (defaults to COURIER_RECONCILE_LIMIT or 100).",
    ),
    concurrency: int | None = typer.Option(
        None,
        min=1,
        max=50,
        help="Maximum concurrent courier polls (defaults to COURIER_RECONCILE_CONCURRENCY or 5).",
    ),
    json_output: bool = typer.Option(
        False,
        "--json",
        help="Emit machine-readable JSON output.",
    ),
) -> None:
    try:
        resolved_limit = (
            limit
            if limit is not None
            else _read_int_env("COURIER_RECONCILE_LIMIT", default=_DEFAULT_RECONCILE_LIMIT, minimum=1)
        )
        resolved_concurrency = (
            concurrency
            if concurrency is not None
            else _read_int_env(
                "COURIER_RECONCILE_CONCURRENCY",
                default=_DEFAULT_CONCURRENCY,
                minimum=1,
                maximum=50,
            )
        )
    except ValueError as exc:
        typer.echo(f"Invalid reconcile configuration: {exc}", err=True)
        raise typer.Exit(code=2) from exc

    explicit_numbers: list[str] = list(tracking_number or ())
    if tracking_file is not None:
        try:
            explicit_numbers.extend(_read_tracking_file(tracking_file))
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            typer.echo(f"Failed to read tracking file: {exc}", err=True)
            raise typer.Exit(code=2) from exc

    try:
        summary = asyncio.run(
            _execute_reconcile_command(
                obj=ctx.obj,
                explicit_tracking_numbers=explicit_numbers,
                limit=resolved_limit,
                concurrency=resolved_concurrency,
            )
        )
    except _MissingTrackingSourceError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=2) from None
    except LookupError:
        typer.echo(
            "Courier sync service is not wired for standalone CLI execution. "
            "Bind CourierCliContext in entrypoints/cli.py.",
            err=True,
        )
        raise typer.Exit(code=1) from None
    except (RuntimeError, ValueError) as exc:
        detail = str(exc) if "://" not in str(exc) else "Check configuration and connectivity."
        typer.echo(f"Courier reconcile failed ({type(exc).__name__}): {detail}", err=True)
        raise typer.Exit(code=1) from exc
    except Exception as exc:
        typer.echo(f"Courier reconcile failed ({type(exc).__name__}).", err=True)
        raise typer.Exit(code=1) from exc

    if json_output:
        typer.echo(json.dumps(summary.to_dict()))
    else:
        typer.echo(
            f"Reconcile complete: total={len(summary.items)}, reconciled={summary.reconciled}, "
            f"not_found={summary.not_found}, failed={summary.failed}"
        )
        for item in summary.items:
            if item.outcome == "reconciled":
                typer.echo(
                    f"  OK {item.tracking_number} -> order={item.order_id} "
                    f"status={item.status} courier={item.courier}"
                )
            elif item.outcome == "not_found":
                typer.echo(f"  MISS {item.tracking_number} -> not_found")
            else:
                typer.echo(f"  ERR {item.tracking_number} -> {item.error}")

    if summary.failed > 0:
        raise typer.Exit(code=1)
