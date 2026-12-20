# Guided Retail Navigation Chatbot — System Design

* **Project:** `ecommerce-chatbot`
* **Paradigm:** Deterministic, button-driven state machine (zero LLM inference)
* **Locales at Launch:** English (`en`) and Swahili (`sw`) — extendable via Git-versioned flow bundles
* **Launch Channels:** Mobile app and web chat widget (designed to extend to WhatsApp, Instagram, and SMS)
* **Policy / Flow Version:** `POLICY_VERSION=2026-12` / `ACTIVE_FLOW_VERSION=2026.12.1`
* **Last Updated:** 2026-12-21

This specification captures product goals, non-functional targets, flow design, API/error contracts, data modeling, security/compliance safeguards, testing strategy, and rollout plan. For runtime topology, diagrams, and worker internals, see [`docs/architecture.md`](architecture.md).

## 1. Goals, KPIs & Non-Functional Requirements

### Product Goals & Success Metrics

| Metric | Target | Notes |
| --- | --- | --- |
| Taps to answer | **< 3 taps** | Common retail navigation journeys via prioritized button menus |
| Containment rate | **> 70%** | Resolved end-to-end without human escalation |
| Agent handoff rate | **< 20%** | Escalations routed through `handoff_tickets` |
| Flow telemetry | Tracked per node | Monitors node drop-offs and button-tap distribution |

### Non-Functional Requirements

| Attribute | Target | Implementation Mechanism |
| --- | --- | --- |
| Availability | **99.9%** | Stateless ECS Fargate tasks across ALB + `/readyz` health gating ([ADR 0003](adr/0003-ecs-fargate-over-eks.md)) |
| End-to-end latency | **<= 1.5s p95** | Zero LLM overhead, read-through Valkey cache, and `1200ms` outbound deadline |
| Concurrency | **5,000 concurrent sessions** | Low-bandwidth compact JSON payloads + dual Valkey pools (`VALKEY_MAX_CONNECTIONS=50` default) |
| Locales & UI cap | EN / SW, **<= 20-char button labels** | Enforced in CI by `chatbot flows validate` |

### Non-Goals

* Free-form generative AI / open-ended NLP intent parsing.
* Persisting payment card data, raw OTP codes, raw webhook bodies, or unmasked phone numbers in logs or transcripts.
* Live admin CMS editing of production conversation graphs (all flows live in Git; see [ADR 0005](adr/0005-flows-in-git-not-database.md)).

## 2. Design Evolution from Initial Draft

| Area | Earlier Draft | Current Implementation |
| --- | --- | --- |
| Session & cache store | Single Redis instance | Split **dual Valkey** (`noeviction` for sessions/tokens/OTP/rate limits vs. `volatile-lru` for caches; [ADR 0004](adr/0004-valkey-noeviction-sessions.md)) |
| Button payloads | Client-visible strings (e.g., `CAT:OPEN:shoes`, `STOCK:CHECK:SKU123`) | **Opaque server-side `tok_` tokens** (only SHA-256 hash stored in Session Valkey, `1800s` TTL; [ADR 0002](adr/0002-opaque-action-tokens.md)) |
| Flow storage & config | Abstract YAML specs | Git-versioned `flows/` directory with JSON Schema validation, EN/SW i18n bundles, and session `flow_version` pinning |

## 3. Flow Engine & Conversation Graph Design

Conversation graphs are declarative, Git-versioned YAML files under `flows/` loaded at startup by `FlowRegistry.from_directory` (`FLOWS_DIR`, `ACTIVE_FLOW_VERSION`).

### Node Categories

* **`message`:** Sends localized EN/SW copy and prioritized navigation choices.
* **`action`:** Dispatches deterministic internal actions (catalog lookup, stock check, tracking fetch, consent update, restock subscribe).
* **`input`:** Collects constrained user input (e.g., order reference or phone number for guest OTP verification).
* **`condition`:** Branches deterministically on auth state, upstream result, stock band, or consent status.
* **`handoff`:** Creates a support ticket in `handoff_tickets` and transitions to human escalation.

### Core Modules & Safeguards

* **Standard flow modules:** Main menu, product catalog browsing, inventory stock check, order tracking (authenticated JWT and guest OTP), restock alerts, structured fallback, and human agent handoff.
* **Three-strike fallback rule:** Unrecognized inputs increment the session strike count; after **3 strikes**, the flow automatically routes to the handoff node rather than looping indefinitely.
* **Version pinning:** Each active session records `flow_version` so in-flight conversations remain consistent across rolling deployments.
* **Validation gate:** `chatbot flows validate` verifies JSON Schema compliance, node reachability, playthrough integrity, missing EN/SW i18n copy keys, and the **20-character button label limit** per locale.
* **Multi-channel readiness:** Renderers translate the same core engine output into channel-specific envelopes — mobile app and web widget at launch, extensible to WhatsApp, Instagram, and SMS without changing flow logic or domain code.

## 4. Upstream Integrations & Stock Banding

```mermaid
flowchart LR
  Engine[Deterministic Flow Engine<br/>ChatService] --> Catalog[Catalog Service<br/>CATALOG_API_URL]
  Engine --> Inventory[Inventory Service<br/>INVENTORY_API_URL]
  Engine --> OMS[Order Service / OMS<br/>OMS_API_URL]
  Engine --> Courier[Shipping / Courier API<br/>COURIER_API_URL]
  Engine --> SMS[SMS Gateway<br/>OTP Delivery]
```

* **Stock banding (no raw inventory counts):** Product availability renders strictly as **`In stock`**, **`Low stock`**, or **`Out of stock`** to protect inventory data and avoid misleading stale counts.
* **Bounded resilience (`ResilientHttpClient`):** `REQUEST_DEADLINE_MS=1200`, `INTEGRATION_TIMEOUT_MS=450`, `INTEGRATION_BACKOFF_MS=50` (jittered), `INTEGRATION_RETRY_TIMEOUT_MS=500`, retries on `429`/`5xx`, and a `CircuitBreaker` tripping after `5` consecutive failures. On downstream stalls, `ChatService` degrades gracefully by serving cached stock bands or offering agent handoff rather than surfacing raw upstream errors.
* **Read-through Cache Valkey (`volatile-lru`):** Catalog `3600s`, stock bands `45s`, and courier tracking `180s`.
* **Asynchronous updates:** Inbound courier webhooks (`POST /webhooks/courier/{provider}`) enqueue onto SQS (`COURIER_QUEUE_URL`) for `CourierEventConsumer` -> `CourierSyncService`, with `chatbot courier reconcile` (`-t`, `-f`, `-`, or `COURIER_RECONCILE_TRACKING_NUMBERS`) for post-outage recovery.

## 5. API Contract & Error Mapping

### Endpoints

| Endpoint | Contract / Behavior |
| --- | --- |
| `POST /v1/chat/events` | Accepts `ChatEventRequest` (`extra="forbid"`, trimmed strings, control-character scrubbing, idempotency key `120s`, `60/min` rate limit); returns `ChatMessageResponse` containing a summary and prioritized button choices carrying opaque `tok_` tokens |
| `/v1/consent` | Grants or withdraws `ConsentPurpose` (`RESTOCK_ALERT`, `DELIVERY_UPDATE`) with `policy_version` and `channel` |
| `GET /v1/privacy/export` | JWT-authenticated; exports caller's `consent_records` with `Cache-Control: no-store, private` and `Pragma: no-cache` |
| `DELETE /v1/privacy/data` | JWT-authenticated; deletes `consent_records`, `restock_subscriptions`, active sessions (`user_sessions:{user_id}`), and `tok_` indices (`500`/batch) |
| `POST /webhooks/courier/{provider}` | Verifies dual-secret HMAC-SHA256 (`CURRENT`/`PREVIOUS`), `300s` replay skew, `20_480`-byte body cap, `application/json`, and optional `ALLOWED_WEBHOOK_PROVIDERS` |
| `GET /healthz`, `GET /readyz` | Liveness and dependency readiness (`postgres`, `valkey_session`, `valkey_cache`); no `/metrics` route exposed |

OpenAPI documentation routes (`/docs`, `/redoc`, `/openapi.json`) disable automatically when `APP_ENV=production`. The checked-in contract at [`docs/api/openapi.json`](api/openapi.json) is drift-checked in CI.

### Domain Error -> HTTP Envelope Mapping

Domain exceptions inherit from `ChatbotError` (`src/chatbot/domain/errors.py`) and map in `src/chatbot/adapters/inbound/http/error_handlers.py` into uniform JSON error envelopes (`Cache-Control: no-store`) without leaking internal details:

| Domain Exception | HTTP Status | Meaning |
| --- | --- | --- |
| `NotAuthorised` | `403 Forbidden` | Missing/invalid authorization or ownership mismatch |
| `OtpLocked` | `423 Locked` | Guest OTP exceeded `OTP_MAX_ATTEMPTS=3` |
| `RateLimited` | `429 Too Many Requests` | Exceeded session (`60/min`), phone (`5/hr`), or IP (`20/hr`) limit |
| `IntegrationUnavailable` | `503 Service Unavailable` | Upstream dependency failure, open circuit breaker, or unconfigured service |

## 6. Data Modeling & Session State

### PostgreSQL (Async SQLAlchemy 2.0 + Alembic)

Defined in `src/chatbot/adapters/outbound/postgres/models.py` and evolved via `migrations/`:

| Table | Key Columns | Retention / Privacy Handling |
| --- | --- | --- |
| `consent_records` | `user_id`, `purpose` (`RESTOCK_ALERT`, `DELIVERY_UPDATE`), `granted_at`, `withdrawn_at`, `policy_version`, `channel` | Exported by `GET /v1/privacy/export`; deleted by `DELETE /v1/privacy/data` |
| `restock_subscriptions` | `sub_id`, `user_id`, `sku`, optional `variant`, `channel`, notification status | Deleted by `DELETE /v1/privacy/data` |
| `chat_transcripts` | `session_id`, `node_id`, `flow_version`, `sender`, `redacted_payload`, `created_at` | Masked via `security/pii.py`; **no `user_id` column**; purged after **90 days** default via `chatbot retention purge` |
| `handoff_tickets` | `ticket_id`, `session_id`, `reason`, `status`, `created_at` | Explicit purge/erasure schedule pending legal sign-off |
| `webhook_events` | `event_id`, `provider`, `body_hash`, `received_at`, `processed_at` | Hash-only deduplication record (raw webhook body never stored) |

### Dual Valkey Instances (TLS Enforced in Production)

* **Session Valkey (`VALKEY_SESSION_URL`, `noeviction`):** `session:{session_id}` (CAS versioning, `1800s` TTL), `user_sessions:{user_id}` erasure index (non-shrinking TTL), SHA-256-hashed `tok_` action tokens (`1800s`, revoked in batches of `500`), OTP HMAC-SHA256 hashes/attempts (`900s`, `SMS_DAILY_CAP=1000`), idempotency keys (`120s`), and rate-limit counters (`60/min`).
* **Cache Valkey (`VALKEY_CACHE_URL`, `volatile-lru`):** Catalog (`3600s`), stock bands (`45s`), and courier tracking (`180s`).

## 7. Security, Privacy & KDPA Compliance

* **Authentication & secrets:** Asymmetric JWT verification (`PyJWT[crypto]` via `JWT_PUBLIC_KEY` or `JWKS_URL`); startup guards in `config/settings.py` reject placeholder secrets and plaintext Valkey URLs in production.
* **OTP & webhook abuse defense:** `OTP_HMAC_SECRET` HMAC-SHA256 hashing (raw OTP never stored), `OTP_MAX_ATTEMPTS=3`, `5`/hr per phone, `20`/hr per IP, `SMS_DAILY_CAP=1000`; dual-secret webhook HMAC rotation (`CURRENT`/`PREVIOUS`) with `300s` skew limit.
* **PII masking & observability:** `src/chatbot/security/pii.py` (`redact_text`, `mask_phone`, e.g., `+2547****1234`), `JsonLogFormatter` masking of `otp`/`phone`/`email`, `X-Request-ID` trace correlation, truncated 12-char SHA-256 `user_ref`, and `events.unknown` metric tag capping (`{"event_type": "unknown"}`, raw name logged via `events.unknown_type`).
* **Open compliance gates (tracked in [`docs/compliance/dpia-checklist.md`](compliance/dpia-checklist.md)):**
  * `chat_transcripts` lacks a `user_id` column for immediate per-user erasure (relies on 90-day `chatbot retention purge`).
  * `GET /v1/privacy/export` returns `consent_records` only (confirm with legal whether to include `restock_subscriptions` and `handoff_tickets`).
  * Explicit `handoff_tickets` / `webhook_events` retention schedule, AWS `af-south-1` cross-border transfer safeguards, vendor DPAs, `ALLOWED_WEBHOOK_PROVIDERS` production env list, and concrete `NotificationPort` selection for `entrypoints/worker.py`.

## 8. Queue Worker Reliability Semantics

Both `CourierEventConsumer` and `EventsConsumer` return `bool` to `entrypoints/worker.py`:

* **`True`:** Processed cleanly -> worker deletes message from SQS (`worker.message_acked`).
* **`False`:** Malformed envelope, oversized payload (`> 262_144` bytes), or unconfigured dependency (e.g., `NotificationPort` unset) -> logs `worker.message_rejected` and leaves message in-flight.
* **Raised exception:** Transient DB, cache, or upstream error -> logs `worker.message_error` and leaves message in-flight for retry.
* **Exhausted retries (`ApproximateReceiveCount >= WORKER_MAX_RECEIVE_COUNT`, default `5`):** Logs `worker.message_dlq_eligible` and increments `worker.message_dlq`; moves via SQS `RedrivePolicy` (`WORKER_DIRECT_DLQ_FORWARD=false`) or explicit DLQ forwarding (`true`, LocalStack/non-redrive queues).

## 9. Testing Strategy & Quality Gates

| Layer / Gate | Tooling | Coverage Focus |
| --- | --- | --- |
| Unit tests (`tests/unit/`) | `pytest`, `pytest-asyncio`, `hypothesis` | Domain invariants, flow engine transitions, three-strike fallback, OTP/token/PII security, consumer ACK/DLQ rules |
| Flow validation | `chatbot flows validate` | JSON Schema compliance, reachability, playthrough integrity, EN/SW i18n parity, 20-char button limits |
| Integration tests (`tests/integration/`) | `testcontainers` (Postgres + Valkey) | Async SQLAlchemy repositories, Alembic migrations, Valkey CAS & batched token revocation |
| Contract & API tests (`tests/contract/`, `tests/api/`) | `respx`, FastAPI test client | `ResilientHttpClient` deadline/retry/breaker behavior, webhook HMAC/size checks, error envelopes, OpenAPI drift |
| Static & boundary checks | `ruff`, `mypy`, `import-linter` | Code style, strict typing, and hexagonal import rules in `pyproject.toml` |

## 10. Delivery Roadmap & Rollout Plan

1. **Discovery:** Finalize retail navigation journeys, EN/SW copy, KDPA/ROPA scope, and upstream API contracts.
2. **Core Engine & Flows:** Build hexagonal core, deterministic state machine, dual-Valkey stores, PostgreSQL repositories, HTTP/SQS/CLI adapters, and Git-versioned `flows/`.
3. **Verification & Readiness:** Pass `pytest`, flow playthrough/validation gates, `import-linter`, `ruff`, `mypy`, OpenAPI drift checks, and pilot DPIA sign-off.
4. **Pilot Launch (10% Traffic):** Route **10%** of storefront chat traffic onto ECS Fargate; monitor latency p95, `/readyz`, `worker.message_dlq`, `otp_locked`, containment (> 70%), and handoff (< 20%).
5. **Full Rollout:** Ramp to 100% after pilot stability, DLQ hygiene, and compliance gates pass.
6. **30-Day Post-Launch Optimization:** Review node drop-offs, button-tap funnels, fallback triggers, and escalation reasons to refine flow branches and EN/SW labels.

## 11. Related Documentation

* **Architecture & diagrams:** [`docs/architecture.md`](architecture.md)
* **Repository layout:** [`docs/project-structure.md`](project-structure.md)
* **OpenAPI contract:** [`docs/api/openapi.json`](api/openapi.json)
* **ADRs:** [`docs/adr/`](adr/)
* **Compliance (KDPA):** [`docs/compliance/`](compliance/)
* **Operational runbooks:** [`docs/runbooks/`](runbooks/)
