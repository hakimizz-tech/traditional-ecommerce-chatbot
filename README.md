# ecommerce-chatbot

Deterministic, button-driven retail navigation assistant built with Python 3.12+, FastAPI, PostgreSQL (async SQLAlchemy 2.0), dual Valkey instances, and AWS SQS. No LLM inference runs in the request path: conversation flows and English (`en`) / Swahili (`sw`) copy are versioned in Git under `flows/` and validated in CI before rollout.

* **Architecture:** Hexagonal (Ports & Adapters) enforced by `import-linter`
* **Configuration:** Twelve-Factor environment variables (`src/chatbot/config/settings.py`)
* **Target Platform:** AWS ECS Fargate (`af-south-1` default region)
* **Locales:** English (`en`) and Swahili (`sw`), `<= 20`-character button labels
* **Last Updated:** 2026-12-21

## Key Highlights

* **Sub-3-tap deterministic navigation:** Menu-driven catalog browsing, banded stock checks (`In stock`, `Low stock`, `Out of stock`), authenticated and guest OTP order tracking, restock alerts, three-strike fallback, and human escalation (`handoff_tickets`).
* **Dual-Valkey isolation ([ADR 0004](docs/adr/0004-valkey-noeviction-sessions.md)):** Separate `noeviction` session instance (`VALKEY_SESSION_URL`) for sessions, `user_sessions:{user_id}` erasure indices, opaque `tok_` action tokens, OTP hashes/attempts, idempotency keys, and rate limits; `volatile-lru` cache instance (`VALKEY_CACHE_URL`) for catalog, stock-band, and courier tracking snapshots.
* **Bounded resilience:** `ResilientHttpClient` enforces `REQUEST_DEADLINE_MS=1200`, `450ms` initial timeout, `50ms` jittered backoff, `500ms` retry timeout (`429`/`5xx`), and a circuit breaker tripping after `5` consecutive failures.
* **Security & KDPA privacy hygiene:** Opaque SHA-256-hashed `tok_` action tokens, HMAC-SHA256 OTPs (raw OTP never stored), dual-secret webhook HMAC verification (`300s` replay window), `extra="forbid"` request validation, PII masking (`security/pii.py` + `JsonLogFormatter`), truncated 12-char SHA-256 `user_ref` logs, and `GET /v1/privacy/export` / `DELETE /v1/privacy/data`.
* **Strict layering:** `import-linter` contracts in `pyproject.toml` enforce `entrypoints -> adapters -> application -> domain` and block framework/infra imports in `domain/` and `application/` as well as outbound/config imports inside `adapters/inbound/`.

## Prerequisites

* **Python 3.12+**
* **[`uv`](https://docs.astral.sh/uv/)** (dependency source of truth: `pyproject.toml` + `uv.lock`)
* **Docker & Docker Compose** (PostgreSQL, Valkey, LocalStack SQS, and local mock APIs)
* **GNU Make**

## Local Quickstart

```bash
# 1. Copy environment template and adjust values if needed
cp .env.example .env

# 2. Install locked Python dependencies
make install
# (equivalent: uv sync --locked)

# 3. Start local services (PostgreSQL, Valkey, LocalStack SQS, mock APIs)
make up
./scripts/wait_for_services.sh

# 4. Run database migrations and seed sample dev data
make migrate
# (equivalent: uv run alembic upgrade head)
uv run python scripts/seed_dev_data.py

# 5. Validate Git-versioned conversation flows and run the API
make flows
make run
```

To run the SQS queue worker in a second terminal:

```bash
uv run python -m chatbot.entrypoints.worker
```

Stop local containers when done:

```bash
make down
```

## Process Entrypoints

All three runtime roles ship from a single stateless OCI image:

| Process | Entrypoint | Purpose |
| --- | --- | --- |
| **Web API** | `chatbot.entrypoints.web:app` (`uvicorn`) | Serves chat, consent, privacy, webhook, `/healthz`, and `/readyz` routes |
| **Queue Worker** | `chatbot.entrypoints.worker` | Long-polls `COURIER_QUEUE_URL` and `EVENTS_QUEUE_URL` (`WORKER_QUEUES`); ACKs on `True`, retries on `False`/exceptions |
| **Ops CLI** | `chatbot.entrypoints.cli` (Typer) | Runs `flows`, `retention purge`, and `courier reconcile` commands |

## HTTP API Surface

OpenAPI UI routes (`/docs`, `/redoc`, `/openapi.json`) disable automatically when `APP_ENV=production`. Metrics emit via `MetricsPort` (`StructuredLogMetrics`) to structured JSON logs — no `/metrics` HTTP route is exposed.

| Endpoint | Purpose | Key Controls |
| --- | --- | --- |
| `GET /healthz` | Liveness probe | Public; checks process responsiveness only |
| `GET /readyz` | Readiness probe | Checks `postgres` (`SELECT 1`), `valkey_session`, and `valkey_cache` (`ping_valkey`) |
| `POST /v1/chat/events` | Advances chat state machine | `extra="forbid"`, `120s` idempotency key, `60/min` rate limit, opaque `tok_` tokens |
| `/v1/consent` | Grants/withdraws `ConsentPurpose` | `RESTOCK_ALERT` / `DELIVERY_UPDATE` stored in `consent_records` |
| `GET /v1/privacy/export` | Exports caller's `consent_records` | JWT auth (`user_id`); `Cache-Control: no-store, private`, `Pragma: no-cache` |
| `DELETE /v1/privacy/data` | Erases consents, restock alerts, active sessions & `tok_` tokens | JWT auth (`user_id`); batched (`500`) revocation via `user_sessions:{user_id}` |
| `POST /webhooks/courier/{provider}` | Verifies & enqueues courier updates to SQS | Dual-secret HMAC-SHA256, `300s` skew, `20_480`-byte cap, `application/json`, optional `ALLOWED_WEBHOOK_PROVIDERS` |

See [`docs/api/openapi.json`](docs/api/openapi.json) for the checked-in OpenAPI schema.

## Development & Quality Commands

### `Makefile` Targets

| Target | Purpose |
| --- | --- |
| `make install` | Install dependencies via `uv sync` |
| `make up` / `make down` | Start / stop local `docker-compose.yml` stack |
| `make run` | Run FastAPI web server locally (`uvicorn`) |
| `make migrate` | Apply Alembic database migrations (`alembic upgrade head`) |
| `make format` | Format code |
| `make lint` | Run `ruff` lint checks |
| `make typecheck` | Run `mypy` static type checking |
| `make arch` | Run `import-linter` hexagonal boundary contracts |
| `make flows` | Run `chatbot flows validate` (schema, reachability, EN/SW i18n, 20-char button caps) |
| `make test` | Run unit tests (`tests/unit/`) |
| `make test-all` | Run unit, integration, contract, API, and flow validation suites |
| `make check` | Aggregate CI-style validation checks |
| `make openapi` | Regenerate `docs/api/openapi.json` from `create_app` |

### Operational CLI (`chatbot`)

```bash
# List and validate conversation flows (requires no DB/Valkey)
chatbot flows list
chatbot flows validate

# Purge expired redacted chat transcripts (90-day default cutoff)
chatbot retention purge

# Reconcile missed courier shipment statuses
chatbot courier reconcile -t TRK123456 -t TRK789012
chatbot courier reconcile -f affected-tracking.txt
cat affected-tracking.txt | chatbot courier reconcile -
```

## Key Environment Variables

See `.env.example` for local defaults. Production startup validation in `src/chatbot/config/settings.py` blocks plaintext Valkey URLs, missing JWT config, and placeholder secrets when `APP_ENV=production`.

| Group | Variables |
| --- | --- |
| **Runtime & Flows** | `APP_ENV`, `AWS_REGION` (`af-south-1`), `POLICY_VERSION`, `FLOWS_DIR`, `ACTIVE_FLOW_VERSION` |
| **Storage & Cache** | `DATABASE_URL`, `VALKEY_SESSION_URL` (`valkeys://`/`rediss://` in prod, `noeviction`), `VALKEY_CACHE_URL` (TLS in prod, `volatile-lru`) |
| **Queues & Worker** | `COURIER_QUEUE_URL`, `EVENTS_QUEUE_URL`, `COURIER_DLQ_URL`, `WORKER_QUEUES`, `WORKER_MAX_RECEIVE_COUNT` (`5`), `WORKER_DIRECT_DLQ_FORWARD` (`false` on AWS, `true` for LocalStack/non-redrive queues) |
| **Upstream APIs** | `CATALOG_API_URL`, `INVENTORY_API_URL`, `OMS_API_URL`, `COURIER_API_URL`, `REQUEST_DEADLINE_MS` (`1200`) |
| **Security & Limits** | `JWT_PUBLIC_KEY` / `JWKS_URL`, `WEBHOOK_HMAC_SECRET_CURRENT`, `WEBHOOK_HMAC_SECRET_PREVIOUS`, `ALLOWED_WEBHOOK_PROVIDERS`, `OTP_HMAC_SECRET`, `SMS_DAILY_CAP` (`1000`), `SESSION_TTL_SECONDS` (`1800`) |



## Documentation

* **System architecture & diagrams:** [`docs/architecture.md`](docs/architecture.md)
* **Product & system design spec:** [`docs/ecommerce-chatbot-design.md`](docs/ecommerce-chatbot-design.md)
* **Repository structure:** [`docs/project-structure.md`](docs/project-structure.md)
* **OpenAPI contract:** [`docs/api/openapi.json`](docs/api/openapi.json)
* **Architecture Decision Records (ADRs):**
  * [0001 — Hexagonal Architecture](docs/adr/0001-hexagonal-architecture.md)
  * [0002 — Opaque Server-Side Action Tokens](docs/adr/0002-opaque-action-tokens.md)
  * [0003 — ECS Fargate over EKS](docs/adr/0003-ecs-fargate-over-eks.md)
  * [0004 — Dual Valkey with `noeviction` Sessions](docs/adr/0004-valkey-noeviction-sessions.md)
  * [0005 — Flows in Git, Not Database](docs/adr/0005-flows-in-git-not-database.md)
* **Compliance (KDPA):** [`ropa-summary.md`](docs/compliance/ropa-summary.md), [`dpia-checklist.md`](docs/compliance/dpia-checklist.md), [`odpc-registration-calendar.md`](docs/compliance/odpc-registration-calendar.md)
* **Operational Runbooks:** [`breach-response.md`](docs/runbooks/breach-response.md), [`valkey-failover.md`](docs/runbooks/valkey-failover.md), [`courier-outage.md`](docs/runbooks/courier-outage.md), [`otp-fraud-spike.md`](docs/runbooks/otp-fraud-spike.md)

## Deployment & Rollback

* Deploy stateless web, worker, and CLI task definitions on **AWS ECS Fargate** ([ADR 0003](docs/adr/0003-ecs-fargate-over-eks.md)).
* Set `ALLOWED_WEBHOOK_PROVIDERS`, production secrets, and complete open items in [`docs/compliance/dpia-checklist.md`](docs/compliance/dpia-checklist.md) before go-live.
* Roll back by redeploying the previous known-good immutable container image tag; revert flow copy/graph changes via Git commit or `ACTIVE_FLOW_VERSION`.

## License

MIT License — see [`LICENSE`](LICENSE).
