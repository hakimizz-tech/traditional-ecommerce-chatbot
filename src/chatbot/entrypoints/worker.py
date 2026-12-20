from __future__ import annotations

import asyncio
import hashlib
import json
import os
import signal
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal, Protocol
from urllib.parse import urlsplit

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from chatbot.adapters.inbound.queue.courier_consumer import CourierEventConsumer
from chatbot.adapters.inbound.queue.events_consumer import EventsConsumer
from chatbot.adapters.outbound.http.base_client import ResilientHttpClient
from chatbot.adapters.outbound.http.courier_client import HttpCourierClient
from chatbot.adapters.outbound.postgres.engine import create_engine, create_session_factory
from chatbot.adapters.outbound.postgres.restock_repo import PostgresRestockRepository
from chatbot.adapters.outbound.postgres.webhook_event_repo import PostgresWebhookEventRepository
from chatbot.application.ports.metrics import MetricsPort
from chatbot.application.ports.notification import NotificationPort
from chatbot.application.services.courier_sync_service import CourierSyncService
from chatbot.config.settings import Settings, load_settings
from chatbot.observability.logging import get_logger
from chatbot.observability.metrics import StructuredLogMetrics

_logger = get_logger("chatbot.worker")

MessageOutcome = Literal["acked", "rejected", "dlq_routed", "failed", "skipped"]

_DEFAULT_MAX_RECEIVE_COUNT = 5
_DEFAULT_WAIT_TIME_SECONDS = 20
_DEFAULT_BATCH_SIZE = 10
_DEFAULT_VISIBILITY_TIMEOUT_SECONDS = 60
_DEFAULT_CONCURRENCY = 10
_VALID_QUEUE_NAMES = frozenset({"courier", "events"})


class MessageConsumer(Protocol):
    async def handle_message(self, raw_message: Mapping[str, Any]) -> bool: ...


class _SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class QueueWorkerSpec:
    name: str
    queue_url: str
    consumer: MessageConsumer
    dlq_url: str = ""
    max_receive_count: int = _DEFAULT_MAX_RECEIVE_COUNT
    wait_time_seconds: int = _DEFAULT_WAIT_TIME_SECONDS
    max_number_of_messages: int = _DEFAULT_BATCH_SIZE
    visibility_timeout_seconds: int = _DEFAULT_VISIBILITY_TIMEOUT_SECONDS
    concurrency: int = _DEFAULT_CONCURRENCY
    route_to_dlq_on_max_receive: bool = False
    empty_poll_sleep_seconds: float = 0.05
    error_backoff_seconds: float = 1.0


def _derive_endpoint_url(queue_url: str, explicit_endpoint: str | None) -> str | None:
    if explicit_endpoint and explicit_endpoint.strip():
        return explicit_endpoint.strip()
    parts = urlsplit(queue_url)
    host = (parts.hostname or "").lower()
    if parts.scheme and parts.netloc and host and not host.endswith(".amazonaws.com"):
        return f"{parts.scheme}://{parts.netloc}"
    return None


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


def _read_bool_env(name: str, default: bool = False) -> bool:
    raw = os.getenv(name, "").strip().lower()
    if not raw:
        return default
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"Environment variable {name} must be a boolean")


def _read_enabled_queues() -> frozenset[str]:
    raw = os.getenv("WORKER_QUEUES", "courier,events").strip()
    if not raw:
        return _VALID_QUEUE_NAMES
    selected = frozenset(item.strip().lower() for item in raw.split(",") if item.strip())
    unknown = selected - _VALID_QUEUE_NAMES
    if unknown:
        raise ValueError(f"Unknown WORKER_QUEUES entries: {sorted(unknown)}")
    return selected or _VALID_QUEUE_NAMES


def _parse_receive_count(raw_message: Mapping[str, Any]) -> int:
    attrs = raw_message.get("Attributes")
    if not isinstance(attrs, Mapping):
        return 1
    raw_count = attrs.get("ApproximateReceiveCount")
    if raw_count is None or isinstance(raw_count, bool):
        return 1
    try:
        return max(1, int(str(raw_count).strip()))
    except ValueError:
        return 1


def _safe_message_id(raw_message: Mapping[str, Any]) -> str:
    raw = raw_message.get("MessageId")
    return raw.strip() if isinstance(raw, str) else ""


def _extract_receipt_handle(raw_message: Mapping[str, Any]) -> str:
    raw = raw_message.get("ReceiptHandle")
    return raw.strip() if isinstance(raw, str) else ""


def _serialize_body(raw_message: Mapping[str, Any]) -> str:
    body = raw_message.get("Body", "")
    if isinstance(body, str):
        return body
    if isinstance(body, (bytes, bytearray)):
        return body.decode("utf-8", errors="replace")
    return json.dumps(body, separators=(",", ":"), default=str)


def _copy_dlq_attributes(
    raw_message: Mapping[str, Any],
    queue_name: str,
    receive_count: int,
    failure_reason: str,
) -> dict[str, dict[str, str]]:
    attrs: dict[str, dict[str, str]] = {
        "SourceQueue": {"DataType": "String", "StringValue": queue_name},
        "ReceiveCount": {"DataType": "String", "StringValue": str(receive_count)},
        "FailureReason": {"DataType": "String", "StringValue": failure_reason},
    }
    raw_attrs = raw_message.get("MessageAttributes")
    if isinstance(raw_attrs, Mapping):
        req_entry = raw_attrs.get("X-Request-ID")
        if isinstance(req_entry, Mapping):
            req_val = req_entry.get("StringValue")
            if isinstance(req_val, str) and req_val.strip():
                attrs["X-Request-ID"] = {
                    "DataType": "String",
                    "StringValue": req_val.strip(),
                }
    return attrs


async def _delete_message(
    client: Any,
    queue_url: str,
    receipt_handle: str,
    queue_name: str,
    message_id: str,
    metrics: MetricsPort | None,
) -> bool:
    try:
        await asyncio.to_thread(
            client.delete_message,
            QueueUrl=queue_url,
            ReceiptHandle=receipt_handle,
        )
        return True
    except (BotoCoreError, ClientError, OSError) as exc:
        _logger.error(
            "worker.delete_failed",
            extra={
                "fields": {
                    "queue": queue_name,
                    "message_id": message_id,
                    "error_type": type(exc).__name__,
                }
            },
        )
        if metrics is not None:
            metrics.increment("worker.delete_failed", tags={"queue": queue_name})
        return False


async def _send_to_dlq(
    client: Any,
    spec: QueueWorkerSpec,
    raw_message: Mapping[str, Any],
    message_id: str,
    receive_count: int,
    failure_reason: str,
) -> bool:
    body = _serialize_body(raw_message)
    kwargs: dict[str, Any] = {
        "QueueUrl": spec.dlq_url,
        "MessageBody": body,
        "MessageAttributes": _copy_dlq_attributes(
            raw_message=raw_message,
            queue_name=spec.name,
            receive_count=receive_count,
            failure_reason=failure_reason,
        ),
    }
    if spec.dlq_url.endswith(".fifo"):
        kwargs["MessageGroupId"] = spec.name
        dedup_source = message_id or hashlib.sha256(body.encode("utf-8")).hexdigest()
        kwargs["MessageDeduplicationId"] = dedup_source[:128]
    try:
        await asyncio.to_thread(client.send_message, **kwargs)
        return True
    except (BotoCoreError, ClientError, OSError) as exc:
        _logger.error(
            "worker.dlq_send_failed",
            extra={
                "fields": {
                    "queue": spec.name,
                    "message_id": message_id,
                    "receive_count": receive_count,
                    "error_type": type(exc).__name__,
                }
            },
        )
        return False


async def _handle_exhausted(
    client: Any,
    spec: QueueWorkerSpec,
    raw_message: Mapping[str, Any],
    message_id: str,
    receipt_handle: str,
    receive_count: int,
    failure_reason: str,
    metrics: MetricsPort | None,
) -> bool:
    direct_dlq = bool(spec.route_to_dlq_on_max_receive and spec.dlq_url)
    _logger.error(
        "worker.message_dlq_eligible",
        extra={
            "fields": {
                "queue": spec.name,
                "message_id": message_id,
                "receive_count": receive_count,
                "max_receive_count": spec.max_receive_count,
                "reason": failure_reason,
                "direct_dlq_forward": direct_dlq,
            }
        },
    )
    if metrics is not None:
        metrics.increment("worker.message_dlq", tags={"queue": spec.name})
    if not direct_dlq:
        return False

    sent = await _send_to_dlq(
        client=client,
        spec=spec,
        raw_message=raw_message,
        message_id=message_id,
        receive_count=receive_count,
        failure_reason=failure_reason,
    )
    if not sent:
        return False

    deleted = await _delete_message(
        client=client,
        queue_url=spec.queue_url,
        receipt_handle=receipt_handle,
        queue_name=spec.name,
        message_id=message_id,
        metrics=metrics,
    )
    if deleted:
        _logger.info(
            "worker.message_dlq_routed",
            extra={
                "fields": {
                    "queue": spec.name,
                    "message_id": message_id,
                    "receive_count": receive_count,
                    "reason": failure_reason,
                }
            },
        )
    return deleted


async def process_message(
    client: Any,
    spec: QueueWorkerSpec,
    raw_message: Mapping[str, Any],
    metrics: MetricsPort | None = None,
) -> MessageOutcome:
    message_id = _safe_message_id(raw_message)
    receipt_handle = _extract_receipt_handle(raw_message)
    if not receipt_handle:
        _logger.warning(
            "worker.missing_receipt_handle",
            extra={"fields": {"queue": spec.name, "message_id": message_id}},
        )
        return "skipped"

    receive_count = _parse_receive_count(raw_message)
    try:
        handled = await spec.consumer.handle_message(raw_message)
    except Exception as exc:
        _logger.error(
            "worker.message_error",
            extra={
                "fields": {
                    "queue": spec.name,
                    "message_id": message_id,
                    "receive_count": receive_count,
                    "max_receive_count": spec.max_receive_count,
                    "error_type": type(exc).__name__,
                }
            },
        )
        if metrics is not None:
            metrics.increment("worker.message_failed", tags={"queue": spec.name})
        if receive_count >= spec.max_receive_count:
            routed = await _handle_exhausted(
                client=client,
                spec=spec,
                raw_message=raw_message,
                message_id=message_id,
                receipt_handle=receipt_handle,
                receive_count=receive_count,
                failure_reason=f"exception:{type(exc).__name__}",
                metrics=metrics,
            )
            if routed:
                return "dlq_routed"
        return "failed"

    if handled:
        deleted = await _delete_message(
            client=client,
            queue_url=spec.queue_url,
            receipt_handle=receipt_handle,
            queue_name=spec.name,
            message_id=message_id,
            metrics=metrics,
        )
        if not deleted:
            return "failed"
        if metrics is not None:
            metrics.increment("worker.message_acked", tags={"queue": spec.name})
        return "acked"

    _logger.warning(
        "worker.message_rejected",
        extra={
            "fields": {
                "queue": spec.name,
                "message_id": message_id,
                "receive_count": receive_count,
                "max_receive_count": spec.max_receive_count,
                "reason": "consumer_returned_false",
            }
        },
    )
    if metrics is not None:
        metrics.increment("worker.message_rejected", tags={"queue": spec.name})
    if receive_count >= spec.max_receive_count:
        routed = await _handle_exhausted(
            client=client,
            spec=spec,
            raw_message=raw_message,
            message_id=message_id,
            receipt_handle=receipt_handle,
            receive_count=receive_count,
            failure_reason="consumer_returned_false",
            metrics=metrics,
        )
        if routed:
            return "dlq_routed"
    return "rejected"


async def poll_once(
    client: Any,
    spec: QueueWorkerSpec,
    metrics: MetricsPort | None = None,
) -> list[MessageOutcome]:
    response = await asyncio.to_thread(
        client.receive_message,
        QueueUrl=spec.queue_url,
        MaxNumberOfMessages=max(1, min(spec.max_number_of_messages, 10)),
        WaitTimeSeconds=max(0, min(spec.wait_time_seconds, 20)),
        VisibilityTimeout=max(1, spec.visibility_timeout_seconds),
        AttributeNames=["ApproximateReceiveCount"],
        MessageAttributeNames=["All"],
    )
    raw_messages = response.get("Messages") if isinstance(response, Mapping) else None
    if not isinstance(raw_messages, list) or not raw_messages:
        return []

    semaphore = asyncio.Semaphore(max(1, spec.concurrency))

    async def _run_one(message: Mapping[str, Any]) -> MessageOutcome:
        async with semaphore:
            return await process_message(
                client=client,
                spec=spec,
                raw_message=message,
                metrics=metrics,
            )

    return list(
        await asyncio.gather(
            *(_run_one(msg) for msg in raw_messages if isinstance(msg, Mapping))
        )
    )


async def _sleep_or_stop(stop_event: asyncio.Event, timeout_seconds: float) -> None:
    if timeout_seconds <= 0:
        return
    try:
        await asyncio.wait_for(stop_event.wait(), timeout=timeout_seconds)
    except TimeoutError:
        return


async def run_queue_worker(
    spec: QueueWorkerSpec,
    stop_event: asyncio.Event,
    sqs_client: Any | None = None,
    region_name: str = "af-south-1",
    endpoint_url: str | None = None,
    metrics: MetricsPort | None = None,
) -> None:
    client = sqs_client or boto3.client(
        "sqs",
        region_name=region_name,
        endpoint_url=_derive_endpoint_url(spec.queue_url, endpoint_url),
    )
    _logger.info(
        "worker.started",
        extra={
            "fields": {
                "queue": spec.name,
                "max_receive_count": spec.max_receive_count,
                "direct_dlq_forward": bool(spec.route_to_dlq_on_max_receive and spec.dlq_url),
            }
        },
    )
    while not stop_event.is_set():
        try:
            outcomes = await poll_once(client=client, spec=spec, metrics=metrics)
        except asyncio.CancelledError:
            raise
        except (BotoCoreError, ClientError, OSError) as exc:
            _logger.error(
                "worker.poll_error",
                extra={"fields": {"queue": spec.name, "error_type": type(exc).__name__}},
            )
            if metrics is not None:
                metrics.increment("worker.poll_error", tags={"queue": spec.name})
            await _sleep_or_stop(stop_event, spec.error_backoff_seconds)
            continue

        if not outcomes:
            await _sleep_or_stop(stop_event, spec.empty_poll_sleep_seconds)

    _logger.info("worker.stopped", extra={"fields": {"queue": spec.name}})


async def run_workers(
    specs: Sequence[QueueWorkerSpec],
    stop_event: asyncio.Event | None = None,
    sqs_client: Any | None = None,
    region_name: str = "af-south-1",
    endpoint_url: str | None = None,
    metrics: MetricsPort | None = None,
) -> None:
    if not specs:
        raise ValueError("At least one QueueWorkerSpec must be provided")
    resolved_stop = stop_event or asyncio.Event()
    await asyncio.gather(
        *(
            run_queue_worker(
                spec=spec,
                stop_event=resolved_stop,
                sqs_client=sqs_client,
                region_name=region_name,
                endpoint_url=endpoint_url,
                metrics=metrics,
            )
            for spec in specs
        )
    )


def build_worker_specs(
    settings: Settings,
    courier_consumer: CourierEventConsumer,
    events_consumer: EventsConsumer,
    enabled_queues: frozenset[str] | None = None,
    max_receive_count: int | None = None,
    wait_time_seconds: int | None = None,
    batch_size: int | None = None,
    visibility_timeout_seconds: int | None = None,
    concurrency: int | None = None,
    route_to_dlq_on_max_receive: bool | None = None,
) -> list[QueueWorkerSpec]:
    selected = enabled_queues if enabled_queues is not None else _read_enabled_queues()
    resolved_max_receive = (
        max_receive_count
        if max_receive_count is not None
        else _read_int_env("WORKER_MAX_RECEIVE_COUNT", _DEFAULT_MAX_RECEIVE_COUNT, minimum=1)
    )
    resolved_wait = (
        wait_time_seconds
        if wait_time_seconds is not None
        else _read_int_env(
            "WORKER_WAIT_TIME_SECONDS", _DEFAULT_WAIT_TIME_SECONDS, minimum=0, maximum=20
        )
    )
    resolved_batch = (
        batch_size
        if batch_size is not None
        else _read_int_env("WORKER_BATCH_SIZE", _DEFAULT_BATCH_SIZE, minimum=1, maximum=10)
    )
    resolved_visibility = (
        visibility_timeout_seconds
        if visibility_timeout_seconds is not None
        else _read_int_env(
            "WORKER_VISIBILITY_TIMEOUT_SECONDS", _DEFAULT_VISIBILITY_TIMEOUT_SECONDS, minimum=1
        )
    )
    resolved_concurrency = (
        concurrency
        if concurrency is not None
        else _read_int_env("WORKER_CONCURRENCY", _DEFAULT_CONCURRENCY, minimum=1, maximum=100)
    )
    resolved_direct_dlq = (
        route_to_dlq_on_max_receive
        if route_to_dlq_on_max_receive is not None
        else _read_bool_env("WORKER_DIRECT_DLQ_FORWARD", default=False)
    )

    specs: list[QueueWorkerSpec] = []
    if "courier" in selected:
        specs.append(
            QueueWorkerSpec(
                name="courier",
                queue_url=settings.courier_queue_url,
                dlq_url=settings.courier_dlq_url,
                consumer=courier_consumer,
                max_receive_count=resolved_max_receive,
                wait_time_seconds=resolved_wait,
                max_number_of_messages=resolved_batch,
                visibility_timeout_seconds=resolved_visibility,
                concurrency=resolved_concurrency,
                route_to_dlq_on_max_receive=resolved_direct_dlq,
            )
        )
    if "events" in selected:
        specs.append(
            QueueWorkerSpec(
                name="events",
                queue_url=settings.events_queue_url,
                dlq_url=settings.events_dlq_url,
                consumer=events_consumer,
                max_receive_count=resolved_max_receive,
                wait_time_seconds=resolved_wait,
                max_number_of_messages=resolved_batch,
                visibility_timeout_seconds=resolved_visibility,
                concurrency=resolved_concurrency,
                route_to_dlq_on_max_receive=resolved_direct_dlq,
            )
        )
    return specs


def _install_signal_handlers(stop_event: asyncio.Event) -> None:
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except (NotImplementedError, ValueError):
            continue


async def run_runtime_worker(
    settings: Settings | None = None,
    notification_port: NotificationPort | None = None,
) -> None:
    resolved = settings or load_settings()
    metrics = StructuredLogMetrics()

    db_engine = create_engine(
        database_url=resolved.database_url.get_secret_value(),
        pool_size=resolved.db_pool_size,
        max_overflow=resolved.db_max_overflow,
    )
    session_factory = create_session_factory(db_engine)
    webhook_event_repo = PostgresWebhookEventRepository(session_factory)
    restock_repo = PostgresRestockRepository(session_factory)

    http_client = ResilientHttpClient(
        service_name="courier",
        base_url=resolved.courier_api_url,
        request_deadline_ms=resolved.request_deadline_ms,
        first_timeout_ms=resolved.integration_timeout_ms,
        retry_timeout_ms=resolved.integration_retry_timeout_ms,
        backoff_ms=resolved.integration_backoff_ms,
    )
    courier_client = HttpCourierClient(http_client)
    courier_sync_service = CourierSyncService(
        courier=courier_client,
        webhook_repo=webhook_event_repo,
        clock=_SystemClock(),
        metrics=metrics,
    )
    courier_consumer = CourierEventConsumer(
        courier_sync_service=courier_sync_service,
        metrics=metrics,
    )
    events_consumer = EventsConsumer(
        notification_port=notification_port,
        restock_repo=restock_repo,
        metrics=metrics,
    )
    specs = build_worker_specs(
        settings=resolved,
        courier_consumer=courier_consumer,
        events_consumer=events_consumer,
    )

    stop_event = asyncio.Event()
    _install_signal_handlers(stop_event)
    try:
        await run_workers(
            specs=specs,
            stop_event=stop_event,
            region_name=resolved.aws_region,
            metrics=metrics,
        )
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


def main() -> None:
    asyncio.run(run_runtime_worker())


if __name__ == "__main__":
    main()
