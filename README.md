# Guided Retail Navigation Chatbot

A deterministic, button-driven e-commerce chatbot built with Python 3.12+, FastAPI, Valkey, PostgreSQL, and hexagonal (ports and adapters) architecture. Shoppers can browse and filter categories, check variant stock bands, track shipments, and escalate to a human agent without free-text NLU or hallucinated inventory.

## Documentation

- [System Design](docs/ecommerce-chatbot-design.md)
- [Project Structure](docs/project-structure.md)
- [Architecture Overview](docs/architecture.md)

## Prerequisites

- Python 3.12
- [uv](https://docs.astral.sh/uv/)
- Docker and Docker Compose

## Quick Start

```bash
cp .env.example .env
uv lock
make install
make up
make migrate
make run
```

To run `web` and `worker` inside containers against the local Compose stack instead of on the host:

```bash
docker compose --profile app up --build
```

## Process Types

| Process | Entrypoint | Purpose |
| --- | --- | --- |
| `web` | `uvicorn chatbot.entrypoints.web:app` | HTTP API for chat events, webhooks, consent, privacy, and health checks |
| `worker` | `python -m chatbot.entrypoints.worker` | SQS consumer for courier webhook events and domain notifications |
| `poller` | `chatbot courier reconcile` | Scheduled one-off reconciliation task (configured in `deploy/ecs/`) |
| `migrate` | `alembic upgrade head` | One-off schema migration executed before shifting release traffic |

`Procfile` is provided for local process runners only; ECS task definitions under `deploy/ecs/` are authoritative for staging and production.

## Configuration

Runtime configuration follows Twelve-Factor III: every environment-specific value comes from environment variables validated at startup by `src/chatbot/config/settings.py`. Use `.env.example` as your reference and never commit `.env` or secrets.

In staging and production, startup validation requires `rediss://` URLs for both `VALKEY_SESSION_URL` and `VALKEY_CACHE_URL`, separate session and cache instances, a JWT verification key source (`JWKS_URL` or `JWT_PUBLIC_KEY`), `WEBHOOK_HMAC_SECRET_CURRENT`, and `OTP_HMAC_SECRET`.

## Testing and Quality Gates

| Command | Action |
| --- | --- |
| `make lint` | Run `ruff check` and `ruff format --check` |
| `make format` | Format code and apply safe Ruff fixes |
| `make typecheck` | Run `mypy src` in strict mode |
| `make arch` | Enforce hexagonal boundaries with `import-linter` |
| `make flows` | Validate flow YAML, i18n bundles, reachability, and playthroughs |
| `make test` | Run unit tests under `tests/unit` |
| `make test-all` | Run the full pytest suite |
| `make check` | Run lint, typecheck, arch, flows, and full tests in CI order |

## Adding a New Flow Version

Conversation graphs and locale copy live in Git and ship inside the image so staging and production stay aligned.

1. Copy the latest folder under `flows/v<version>/` (including its `i18n/` subdirectory) to a new version directory.
2. Keep the previous version folder (`N-1`) intact so active sessions stay pinned until they close.
3. Update copy keys in both `en-KE.yaml` and `sw-KE.yaml` while keeping button labels at 20 characters or fewer.
4. Add or update scripted checks in `flows/playthroughs/` and run `make flows`.
5. Update `ACTIVE_FLOW_VERSION` via environment configuration once the new image is deployed.
