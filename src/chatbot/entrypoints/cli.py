from __future__ import annotations

import os
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime

import typer

from chatbot.adapters.inbound.cli.courier import (
    CourierCliContext,
    CourierReconciler,
    TrackingNumbersProvider,
    courier_app,
)
from chatbot.adapters.inbound.cli.flows import flows_app
from chatbot.adapters.inbound.cli.retention import RetentionCliContext, retention_app
from chatbot.application.ports.transcript_repo import TranscriptRepository

app = typer.Typer(
    name="chatbot",
    help="Ecommerce navigation chatbot operational CLI.",
    no_args_is_help=True,
)
app.add_typer(flows_app)
app.add_typer(retention_app)
app.add_typer(courier_app)


class _SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class CliContext:
    retention: RetentionCliContext
    courier: CourierCliContext

    @property
    def transcript_repo_factory(
        self,
    ) -> Callable[[], AbstractAsyncContextManager[TranscriptRepository]] | None:
        return self.retention.transcript_repo_factory

    @property
    def courier_sync_service_factory(
        self,
    ) -> Callable[[], AbstractAsyncContextManager[CourierReconciler]] | None:
        return self.courier.courier_sync_service_factory

    @property
    def tracking_numbers_provider(self) -> TrackingNumbersProvider | None:
        return self.courier.tracking_numbers_provider


def _resolve_database_url() -> str:
    env_url = os.getenv("DATABASE_URL", "").strip()
    if env_url:
        return env_url
    from chatbot.config.settings import load_settings

    return load_settings().database_url.get_secret_value().strip()


def _build_transcript_repo_factory() -> Callable[
    [], AbstractAsyncContextManager[TranscriptRepository]
]:
    @asynccontextmanager
    async def _factory() -> AsyncIterator[TranscriptRepository]:
        from chatbot.adapters.outbound.postgres.engine import (
            create_engine,
            create_session_factory,
        )
        from chatbot.adapters.outbound.postgres.transcript_repo import (
            PostgresTranscriptRepository,
        )

        database_url = _resolve_database_url()
        engine = create_engine(database_url=database_url)
        try:
            yield PostgresTranscriptRepository(create_session_factory(engine))
        finally:
            await engine.dispose()

    return _factory


def _build_courier_sync_service_factory() -> Callable[
    [], AbstractAsyncContextManager[CourierReconciler]
]:
    @asynccontextmanager
    async def _factory() -> AsyncIterator[CourierReconciler]:
        from chatbot.adapters.outbound.http.base_client import ResilientHttpClient
        from chatbot.adapters.outbound.http.courier_client import HttpCourierClient
        from chatbot.adapters.outbound.postgres.engine import (
            create_engine,
            create_session_factory,
        )
        from chatbot.adapters.outbound.postgres.webhook_event_repo import (
            PostgresWebhookEventRepository,
        )
        from chatbot.application.services.courier_sync_service import CourierSyncService
        from chatbot.config.settings import load_settings

        settings = load_settings()
        db_engine = create_engine(
            database_url=settings.database_url.get_secret_value(),
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
        )
        session_factory = create_session_factory(db_engine)
        webhook_event_repo = PostgresWebhookEventRepository(session_factory)
        http_client = ResilientHttpClient(
            service_name="courier",
            base_url=settings.courier_api_url,
            request_deadline_ms=settings.request_deadline_ms,
            first_timeout_ms=settings.integration_timeout_ms,
            retry_timeout_ms=settings.integration_retry_timeout_ms,
            backoff_ms=settings.integration_backoff_ms,
        )
        courier_client = HttpCourierClient(http_client)
        service = CourierSyncService(
            courier=courier_client,
            webhook_repo=webhook_event_repo,
            clock=_SystemClock(),
        )
        try:
            yield service
        finally:
            first_error: Exception | None = None
            for closer in (http_client.close, db_engine.dispose):
                try:
                    await closer()
                except Exception as exc:
                    if first_error is None:
                        first_error = exc
            if first_error is not None:
                raise first_error

    return _factory


def _build_tracking_numbers_provider() -> TrackingNumbersProvider | None:
    raw = os.getenv("COURIER_RECONCILE_TRACKING_NUMBERS", "").strip()
    if not raw:
        return None
    numbers = tuple(item.strip() for item in raw.split(",") if item.strip())
    if not numbers:
        return None
    return lambda: numbers


@app.callback()
def configure_cli_context(ctx: typer.Context) -> None:
    if ctx.obj is not None:
        return
    retention_ctx = RetentionCliContext(
        transcript_repo_factory=_build_transcript_repo_factory(),
    )
    courier_ctx = CourierCliContext(
        courier_sync_service_factory=_build_courier_sync_service_factory(),
        tracking_numbers_provider=_build_tracking_numbers_provider(),
    )
    ctx.obj = CliContext(retention=retention_ctx, courier=courier_ctx)


def main() -> None:
    app()


if __name__ == "__main__":
    main()
