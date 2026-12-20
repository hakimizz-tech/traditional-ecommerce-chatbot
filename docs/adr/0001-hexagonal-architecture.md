# ADR 0001: Hexagonal Architecture (Ports and Adapters)

* **Status:** Accepted
* **Date:** 2026-12

## Context

`ecommerce-chatbot` exposes multiple inbound interfaces (FastAPI HTTP endpoints, SQS queue consumers, and operational Typer CLI commands) and coordinates several outbound dependencies (PostgreSQL via async SQLAlchemy, dual Valkey instances, SQS, and external HTTP APIs for catalog, inventory, OMS, and courier services). Coupling the deterministic navigation state machine directly to web frameworks, ORMs, or vendor SDKs makes business rules brittle, slows unit tests, and increases the cost of swapping providers or channels.

## Decision

Adopt a strict hexagonal (ports and adapters) architecture under `src/chatbot/`:

* **`domain/`**: Pure domain models, value objects, and errors with zero infrastructure dependencies.
* **`application/`**: Protocol-based `ports/`, the deterministic flow `engine/`, and use-case `services/`.
* **`adapters/inbound/`**: Entry translators for `http/`, `queue/`, and `cli/`. Inbound adapters do not import `chatbot.config` or outbound adapters.
* **`adapters/outbound/`**: Concrete implementations for `postgres/`, `valkey/`, `queue/`, and `http/`.
* **`entrypoints/`**: Composition roots (`container.py`, `web.py`, `worker.py`, `cli.py`) that load configuration, wire concrete adapters to ports, register readiness checks, and manage resource lifecycles.

Boundaries are enforced automatically via `import-linter` contracts configured in `pyproject.toml`:

1. One-way layering: `entrypoints` -> `adapters` -> `application` -> `domain`.
2. Forbidden imports: `domain` and `application` cannot import `fastapi`, `sqlalchemy`, or vendor-specific clients.
3. Adapter isolation: inbound adapters cannot import outbound adapters.

## Consequences

### Positive

* Core state-machine, consent, and sync logic run cleanly in fast unit tests using protocol fakes without Postgres, Valkey, SQS, or HTTP servers.
* Channel renderers, HTTP routes, and SQS consumers remain thin transport layers that share identical validation and error semantics.
* `adapters/inbound/http/app.py` accepts injected settings and lifespan hooks, keeping tests decoupled from environment bootstrap.

### Trade-offs

* Adds protocol definitions, thin adapter wrappers, and explicit wiring in `entrypoints/`.
* Requires periodic `import-linter` checks in CI to prevent accidental cross-layer imports as features grow.

## Alternatives Considered

* **Framework-centric layered MVC:** Placing orchestration directly inside FastAPI routes and SQLAlchemy sessions reduces initial boilerplate, but tightly binds business rules to HTTP lifecycles, complicates SQS worker/CLI reuse, and degrades test isolation.
* **Concrete service imports across adapters:** Skipping protocol ports speeds early coding, but turns every unit test into a mock-heavy integration test and removes automated architectural drift protection.
