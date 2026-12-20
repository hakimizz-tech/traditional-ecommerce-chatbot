from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from chatbot.adapters.outbound.postgres.consent_repo import PostgresConsentRepository
from chatbot.adapters.outbound.postgres.engine import create_engine, create_session_factory
from chatbot.adapters.outbound.postgres.restock_repo import PostgresRestockRepository
from chatbot.adapters.outbound.postgres.transcript_repo import PostgresTranscriptRepository
from chatbot.adapters.outbound.queue.sqs_publisher import SqsEventPublisher
from chatbot.adapters.outbound.valkey.client import (
    close_valkey_client,
    create_valkey_client,
    ping_valkey,
)
from chatbot.adapters.outbound.valkey.idempotency_store import ValkeyIdempotencyStore
from chatbot.adapters.outbound.valkey.rate_limiter import ValkeyRateLimiter
from chatbot.adapters.outbound.valkey.session_store import ValkeySessionStore
from chatbot.adapters.outbound.valkey.token_store import ValkeyTokenStore
from chatbot.application.engine.action_registry import ActionRegistry
from chatbot.application.engine.flow_registry import FlowRegistry
from chatbot.application.services.chat_service import ChatService
from chatbot.application.services.consent_service import ConsentService
from chatbot.config.constants import POLICY_VERSION
from chatbot.config.settings import Settings, load_settings
from chatbot.observability.metrics import StructuredLogMetrics

ReadinessCheck = Callable[[], Awaitable[bool]]


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class UuidGenerator:
    def new_id(self, prefix: str = "") -> str:
        return f"{prefix}{uuid.uuid4().hex}"


async def check_postgres(engine: AsyncEngine) -> bool:
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except (SQLAlchemyError, OSError, TimeoutError):
        return False


async def check_valkey(client: Any) -> bool:
    return await ping_valkey(client)


@dataclass(frozen=True, slots=True)
class Container:
    settings: Settings
    clock: SystemClock
    id_gen: UuidGenerator
    flow_registry: FlowRegistry
    action_registry: ActionRegistry
    db_engine: AsyncEngine
    db_session_factory: async_sessionmaker[AsyncSession]
    session_valkey_client: Any
    cache_valkey_client: Any
    session_store: ValkeySessionStore
    token_store: ValkeyTokenStore
    rate_limiter: ValkeyRateLimiter
    idempotency_store: ValkeyIdempotencyStore
    event_publisher: SqsEventPublisher
    metrics: StructuredLogMetrics
    chat_service: ChatService
    consent_service: ConsentService
    readiness_checks: dict[str, ReadinessCheck]

    async def aclose(self) -> None:
        errors: list[Exception] = []
        for closer in (
            partial(close_valkey_client, self.session_valkey_client),
            partial(close_valkey_client, self.cache_valkey_client),
            self.db_engine.dispose,
        ):
            try:
                await closer()
            except Exception as exc:
                errors.append(exc)
        if errors:
            raise errors[0]


def build_container(settings: Settings | None = None) -> Container:
    resolved = settings or load_settings()
    clock = SystemClock()
    id_gen = UuidGenerator()
    metrics = StructuredLogMetrics()

    flow_registry = FlowRegistry.from_directory(
        flows_dir=Path(resolved.flows_dir),
        active_version=resolved.active_flow_version,
    )
    action_registry = ActionRegistry()

    db_engine = create_engine(
        database_url=resolved.database_url.get_secret_value(),
        pool_size=resolved.db_pool_size,
        max_overflow=resolved.db_max_overflow,
    )
    db_session_factory = create_session_factory(db_engine)

    session_valkey_client = create_valkey_client(
        url=resolved.valkey_session_url.get_secret_value(),
        max_connections=resolved.valkey_max_connections,
    )
    cache_valkey_client = create_valkey_client(
        url=resolved.valkey_cache_url.get_secret_value(),
        max_connections=resolved.valkey_max_connections,
    )

    session_store = ValkeySessionStore(session_valkey_client)
    token_store = ValkeyTokenStore(session_valkey_client)
    rate_limiter = ValkeyRateLimiter(session_valkey_client)
    idempotency_store = ValkeyIdempotencyStore(session_valkey_client)

    consent_repo = PostgresConsentRepository(db_session_factory)
    restock_repo = PostgresRestockRepository(db_session_factory)
    transcript_repo = PostgresTranscriptRepository(db_session_factory)

    event_publisher = SqsEventPublisher(
        courier_queue_url=resolved.courier_queue_url,
        events_queue_url=resolved.events_queue_url,
        region_name=resolved.aws_region,
    )

    chat_service = ChatService(
        flow_registry=flow_registry,
        action_registry=action_registry,
        session_store=session_store,
        token_store=token_store,
        idempotency_store=idempotency_store,
        transcript_repo=transcript_repo,
        event_publisher=event_publisher,
        clock=clock,
        metrics=metrics,
        session_ttl_seconds=resolved.session_ttl_seconds,
        idempotency_ttl_seconds=resolved.idempotency_ttl_seconds,
        request_deadline_ms=resolved.request_deadline_ms,
    )

    consent_service = ConsentService(
        consent_repo=consent_repo,
        restock_repo=restock_repo,
        clock=clock,
        policy_version=POLICY_VERSION,
        session_store=session_store,
        session_index=session_store,
        token_store=token_store,
    )

    readiness_checks: dict[str, ReadinessCheck] = {
        "valkey_session": partial(check_valkey, session_valkey_client),
        "valkey_cache": partial(check_valkey, cache_valkey_client),
        "postgres": partial(check_postgres, db_engine),
    }

    return Container(
        settings=resolved,
        clock=clock,
        id_gen=id_gen,
        flow_registry=flow_registry,
        action_registry=action_registry,
        db_engine=db_engine,
        db_session_factory=db_session_factory,
        session_valkey_client=session_valkey_client,
        cache_valkey_client=cache_valkey_client,
        session_store=session_store,
        token_store=token_store,
        rate_limiter=rate_limiter,
        idempotency_store=idempotency_store,
        event_publisher=event_publisher,
        metrics=metrics,
        chat_service=chat_service,
        consent_service=consent_service,
        readiness_checks=readiness_checks,
    )
