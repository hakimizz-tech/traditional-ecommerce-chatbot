# System Architecture

* **Project:** `ecommerce-chatbot` (Guided Retail Navigation Chatbot)
* **Runtime:** Python 3.12+ (`uv` / `pyproject.toml` + `uv.lock`)
* **Deployment Target:** AWS ECS Fargate (`af-south-1` default region)
* **Configuration:** Twelve-Factor environment variables (`src/chatbot/config/settings.py`)
* **Last Updated:** 2026-12-21

This document describes the runtime topology, layer boundaries, request flow, latency budget, storage split, failure modes, and worker semantics of `ecommerce-chatbot`. For design rationale behind specific trade-offs, see [`docs/adr/`](adr/).

## 1. High-Level System Topology

```mermaid
flowchart LR
  Client[Storefront Widget / Client] --> ALB[ALB + WAF]
  Courier[Courier Webhooks] --> ALB
  ALB --> Web[ECS Web Tasks<br/>chatbot.entrypoints.web:app]

  Web --> ChatSvc[ChatService<br/>Flow Engine + Idempotency]
  ChatSvc --> ValkeySess[(Valkey Session<br/>noeviction, TLS)]
  ChatSvc --> ValkeyCache[(Valkey Cache<br/>volatile-lru, TLS)]
  ChatSvc --> PG[(PostgreSQL<br/>Async SQLAlchemy 2.0)]
  ChatSvc --> Upstream[Catalog / Inventory / OMS / Courier APIs]
  ChatSvc --> SMS[SMS Gateway<br/>OTP Delivery]
  Web --> SQS[AWS SQS<br/>courier-events & chat-events]

  SQS --> Worker[ECS Worker Tasks<br/>chatbot.entrypoints.worker]
  SQS -. maxReceiveCount .-> DLQ[SQS DLQs]
  Worker --> CourierSvc[CourierSyncService &<br/>EventsConsumer]
  CourierSvc --> PG
  CourierSvc --> ValkeyCache
  CourierSvc --> Upstream

  CLI[ECS / Ops Tasks<br/>chatbot.entrypoints.cli] --> PG
  CLI --> ValkeyCache
  CLI --> Upstream
```

## 2. Hexagonal Architecture & Import Boundaries

Source code under `src/chatbot/` enforces strict ports-and-adapters isolation checked automatically in CI with `import-linter` (configured in `pyproject.toml`):

1. **One-way dependency flow:** `entrypoints` -> `adapters` -> `application` -> `domain`.
2. **Framework-free core:** `domain/` and `application/` cannot import `fastapi`, `sqlalchemy`, or vendor SDKs/clients.
3. **Adapter isolation:** `adapters/inbound/` cannot import `adapters/outbound/` or `chatbot.config`.

| Layer | Responsibility | Key Modules |
| --- | --- | --- |
| `domain/` | Pure entities, value objects, invariants, and domain errors | Zero external I/O dependencies |
| `application/` | Protocol-based `ports/`, deterministic flow `engine/`, and use-case `services/` | `ChatService`, `CourierSyncService`, `ConsentService`, `OtpService`, `FlowRegistry` |
| `adapters/inbound/` | Transport translation for HTTP, SQS consumers, and Typer CLI | `http/app.py`, `routes/webhooks.py`, `routes/privacy.py`, `queue/courier_consumer.py`, `queue/events_consumer.py`, `cli/` |
| `adapters/outbound/` | Concrete storage, cache, queue, SMS, and resilient HTTP integrations | `postgres/`, `valkey/`, `queue/sqs_publisher.py`, `http/base_client.py`, `http/courier_client.py`, `http/oms_client.py`, `sms/` |
| `entrypoints/` | Process composition roots, config loading, readiness probes, and lifecycle shutdown | `container.py`, `web.py`, `worker.py`, `cli.py` |

See [ADR 0001](adr/0001-hexagonal-architecture.md) for rationale and trade-offs.

## 3. Process Entrypoints

All three runtime roles ship in one stateless OCI image:

| Process | Entrypoint | Responsibility | Readiness / Lifecycle |
| --- | --- | --- | --- |
| **Web API** | `chatbot.entrypoints.web:app` (`uvicorn[standard]`) | Binds the container built in `entrypoints/container.py` to the FastAPI lifecycle; serves chat, consent, privacy, webhook, and health routes behind ALB | `/healthz` for liveness; `/readyz` checks `postgres` (`SELECT 1`), `valkey_session`, and `valkey_cache` (`ping_valkey`) |
| **Queue Worker** | `chatbot.entrypoints.worker` | Long-polls `COURIER_QUEUE_URL` and `EVENTS_QUEUE_URL` around `CourierEventConsumer` and `EventsConsumer` | `SIGINT`/`SIGTERM` graceful shutdown; ACKs on `True`, leaves in-flight on `False` or raised exceptions |
| **Ops CLI** | `chatbot.entrypoints.cli` (Typer) | Mounts `flows`, `retention`, and `courier` sub-apps (`RetentionCliContext`, `CourierCliContext`) | Lazy-imports DB/Valkey/HTTP/settings inside factories so `flows` commands need zero runtime infra |

## 4. HTTP Surface

No `/metrics` route is exposed on the FastAPI router; metrics emit via `MetricsPort` (`StructuredLogMetrics`) into structured JSON logs. OpenAPI UI routes (`/docs`, `/redoc`, `/openapi.json`) disable automatically when `APP_ENV=production`.

| Endpoint | Purpose | Auth / Security Controls |
| --- | --- | --- |
| `GET /healthz` | Process liveness probe | Public; no external dependency checks |
| `GET /readyz` | Dependency readiness probe for ALB target group | Checks `postgres` (`SELECT 1`), `valkey_session`, and `valkey_cache` (`ping_valkey`) |
| `POST /v1/chat/events` | Advances deterministic chat state machine (`ChatEventRequest`) | Strict `extra="forbid"` schema, idempotency key (`120s`), rate limit (`60/min`), opaque `tok_` tokens |
| `/v1/consent` | Grants/withdraws `ConsentPurpose` (`RESTOCK_ALERT`, `DELIVERY_UPDATE`) | Persists to `consent_records` with `policy_version` and `channel` |
| `GET /v1/privacy/export` | Exports caller's `consent_records` | Requires authenticated `user_id` (`PyJWT[crypto]`); `Cache-Control: no-store, private`, `Pragma: no-cache` |
| `DELETE /v1/privacy/data` | Erases `consent_records`, `restock_subscriptions`, active sessions, and `tok_` indices | Requires authenticated `user_id`; revokes `user_sessions:{user_id}` and tokens in batches of `500` |
| `POST /webhooks/courier/{provider}` | Verifies and enqueues courier status updates to SQS | Dual-secret HMAC-SHA256 (`CURRENT`/`PREVIOUS`), `300s` replay skew, `20_480`-byte max, `application/json`, optional `ALLOWED_WEBHOOK_PROVIDERS` |

## 5. Chat Turn Execution Flow

```mermaid
sequenceDiagram
  participant C as Client
  participant W as Web API (FastAPI)
  participant VS as Valkey Session (noeviction)
  participant VC as Valkey Cache (volatile-lru)
  participant S as ChatService / Flow Engine
  participant U as Upstream APIs (<=1200ms)
  participant PG as PostgreSQL

  C->>W: POST /v1/chat/events (session_id, event / tok_)
  W->>VS: Check rate limit & idempotency key
  W->>VS: Load session (flow_version) & resolve SHA-256 tok_
  W->>S: Advance deterministic state machine
  S->>VC: Read-through catalog / stock / tracking cache
  alt Cache miss
    S->>U: ResilientHttpClient (450ms -> 50ms backoff -> 500ms retry)
    U-->>S: Response or fallback
    S->>VC: Populate TTL-bounded cache entry
  end
  S->>VS: Save session via CAS + update user_sessions index
  S->>VS: Issue new opaque tok_ action tokens (1800s TTL)
  S->>PG: Persist redacted chat_transcript (PII masked)
  S-->>W: Rendered turn (EN/SW copy, <=20-char button labels)
  W-->>C: JSON response (X-Request-ID header)
```

Conversation flows and EN/SW i18n bundles live in Git under `flows/` and are pinned per session via `flow_version` ([ADR 0005](adr/0005-flows-in-git-not-database.md)).

## 6. Storage & Messaging Split

| System | Stored Data | Policy / Durability | Default TTL / Retention |
| --- | --- | --- | --- |
| **Session Valkey** (`VALKEY_SESSION_URL`) | `session:{session_id}` (CAS), `user_sessions:{user_id}` erasure index, SHA-256-hashed `tok_` tokens, OTP HMAC hashes/attempts, idempotency keys, rate limits | `noeviction`; TLS (`valkeys://` or `rediss://`) enforced in prod | Sessions/tokens `1800s`, OTP `900s`, idempotency `120s`, rate limits `60/min` |
| **Cache Valkey** (`VALKEY_CACHE_URL`) | Read-through catalog, stock-band, and courier tracking snapshots | `volatile-lru`; TLS enforced in prod | Catalog `3600s`, stock `45s`, tracking `180s` |
| **PostgreSQL** (`DATABASE_URL`) | `consent_records`, `restock_subscriptions`, `chat_transcripts`, `handoff_tickets`, `webhook_events` | Durable relational store; async Alembic migrations (`migrations/`) | `chat_transcripts` purged at **90 days** default via `chatbot retention purge` |
| **AWS SQS + DLQs** | `courier-events` (`COURIER_QUEUE_URL`) and `chat-events` (`EVENTS_QUEUE_URL`) plus DLQs | At-least-once delivery; `WORKER_MAX_RECEIVE_COUNT=5` | Deduplicated via `webhook_events.event_id` and `body_hash` |

See [ADR 0004](adr/0004-valkey-noeviction-sessions.md) for dual-Valkey isolation details.

## 7. Latency Budget & Resilience

All outbound HTTP integrations run through `ResilientHttpClient` (`src/chatbot/adapters/outbound/http/base_client.py`) using `retry_with_deadline` and a `CircuitBreaker`:

| Parameter | Default | Config Setting |
| --- | --- | --- |
| Total request deadline | `1200ms` | `REQUEST_DEADLINE_MS` |
| Initial attempt timeout | `450ms` | `INTEGRATION_TIMEOUT_MS` |
| Jittered retry backoff | `50ms` | `INTEGRATION_BACKOFF_MS` |
| Retry attempt timeout | `500ms` | `INTEGRATION_RETRY_TIMEOUT_MS` |
| Retryable HTTP statuses | `429` and `5xx` | Built into `ResilientHttpClient` |
| Circuit breaker threshold | Trips after `5` consecutive failures | Fail-fast protection during upstream outages |

## 8. Failure Modes & Graceful Degradation

| Failure Mode | System Behavior | Recovery / Runbook |
| --- | --- | --- |
| Upstream Catalog / Inventory / OMS / Courier slow or down | `ResilientHttpClient` retries within `1200ms` and opens circuit breaker after `5` failures; `ChatService` serves cached stock bands or offers agent handoff (`handoff_tickets`) | Auto-recovery on breaker close; [`docs/runbooks/courier-outage.md`](runbooks/courier-outage.md) |
| **Cache Valkey** (`volatile-lru`) down or evicting | Active sessions, tokens, OTPs, and rate limits stay intact; turns experience higher latency and upstream load | Managed failover + lazy warm-up; [`docs/runbooks/valkey-failover.md`](runbooks/valkey-failover.md) |
| **Session Valkey** (`noeviction`) down or OOM | `/readyz` fails (`503`); new chat turns, token lookups, OTP checks, and session erasure fail closed instead of silently losing state | Restore/scale node (never flip to LRU); [`docs/runbooks/valkey-failover.md`](runbooks/valkey-failover.md) |
| **PostgreSQL** unavailable | `/readyz` fails (`503`); consent/privacy/transcript writes error cleanly and worker leaves SQS messages in-flight for retry | RDS recovery; SQS retries drain once healthy |
| **OTP abuse / SMS toll fraud** | Hard caps enforce `3` attempts (`423 otp_locked`), `5`/hr phone, `20`/hr IP, and `SMS_DAILY_CAP=1000` | WAF blocks + tighter caps + secret rotation; [`docs/runbooks/otp-fraud-spike.md`](runbooks/otp-fraud-spike.md) |
| **Secret compromise / PII leak** | Dual-secret webhook HMAC rotation (`CURRENT`/`PREVIOUS`), `OTP_HMAC_SECRET` rotation, batched `tok_` revocation (`500`/batch) | [`docs/runbooks/breach-response.md`](runbooks/breach-response.md) |

## 9. SQS Worker ACK & DLQ Semantics

`entrypoints/worker.py` polls `WORKER_QUEUES` (default `courier,events`) with `WORKER_WAIT_TIME_SECONDS=20`, `WORKER_BATCH_SIZE=10`, `WORKER_VISIBILITY_TIMEOUT_SECONDS=60`, and `WORKER_CONCURRENCY=10`:

* **Consumer returns `True`:** Worker deletes the message from SQS (`worker.message_acked`).
* **Consumer returns `False`:** Malformed envelope, oversized payload (`> 262_144` bytes), or unconfigured dependency (for example `NotificationPort` unset on alert events); worker logs `worker.message_rejected` and leaves the message in-flight for retry.
* **Exception raised:** Transient DB, cache, service, or HTTP errors propagate upward; worker logs `worker.message_error` and leaves the message in-flight.
* **`ApproximateReceiveCount >= WORKER_MAX_RECEIVE_COUNT` (default `5`):** Logs `worker.message_dlq_eligible` and increments `worker.message_dlq`. Keep `WORKER_DIRECT_DLQ_FORWARD=false` (default on AWS) so SQS `RedrivePolicy` moves exhausted messages automatically; set `true` for LocalStack or queues without `RedrivePolicy` to forward directly to `dlq_url` (preserving `X-Request-ID`) and delete the source message only after the DLQ write succeeds.

## 10. Security & Observability

* **Tokens & OTPs:** Opaque `tok_` tokens (SHA-256 stored only, `1800s` TTL, [ADR 0002](adr/0002-opaque-action-tokens.md)) and HMAC-SHA256 OTP hashing (`OTP_HMAC_SECRET`, raw OTP never stored).
* **Startup production guards:** `config/settings.py` blocks plaintext Valkey URLs, missing `JWT_PUBLIC_KEY`/`JWKS_URL`, and placeholder secrets when `APP_ENV=production`.
* **Structured logging & PII hygiene:** `structlog` / `JsonLogFormatter` emits JSON with `X-Request-ID`, truncated 12-char SHA-256 `user_ref`, and automated redaction of `otp`, `phone`, and `email` via `security/pii.py`. Unknown event metric tags cap at `{"event_type": "unknown"}` while logging raw event names in `events.unknown_type`.
* **Deployment model:** Stateless containers on AWS ECS Fargate ([ADR 0003](adr/0003-ecs-fargate-over-eks.md)); roll back by redeploying the previous immutable image tag.

## 11. Related Documentation

* **Design specification:** [`docs/ecommerce-chatbot-design.md`](ecommerce-chatbot-design.md)
* **Repository layout:** [`docs/project-structure.md`](project-structure.md)
* **OpenAPI contract:** [`docs/api/openapi.json`](api/openapi.json)
* **ADRs:** [`docs/adr/`](adr/)
* **Compliance (KDPA):** [`docs/compliance/`](compliance/)
* **Incident runbooks:** [`docs/runbooks/`](runbooks/)
