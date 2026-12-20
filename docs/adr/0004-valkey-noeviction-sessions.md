# ADR 0004: Separate Valkey Instances with `noeviction` for Sessions

* **Status:** Accepted
* **Date:** 2026-12

## Context

The chatbot relies on Valkey for two classes of data with incompatible failure modes:

1. **Correctness- and security-critical state:** Active conversation sessions (`SESSION_TTL_SECONDS`, default `1800s`) with compare-and-swap (CAS) versioning, `user_sessions:{user_id}` erasure indices, opaque action tokens (`1800s` default TTL), idempotency keys (`IDEMPOTENCY_TTL_SECONDS`, default `120s`), and rate-limit counters (`RATE_LIMIT_PER_SESSION_PER_MIN`, default `60`).
2. **Ephemeral read-through cache:** Product catalog entries (`CATALOG_CACHE_TTL_SECONDS`, default `3600s`), stock bands (`STOCK_CACHE_TTL_SECONDS`, default `45s`), and courier tracking snapshots (`TRACKING_CACHE_TTL_SECONDS`, default `180s`).

Placing both on a single eviction-enabled instance allows catalog cache bursts to silently drop active user sessions, invalidate action tokens, break session-erasure index tracking, or reset rate-limit counters.

## Decision

Operate **two logically and physically separate Valkey instances**, configured via `VALKEY_SESSION_URL` and `VALKEY_CACHE_URL` (both enforced to use TLS `valkeys://` or `rediss://` in production):

* **Session instance (`maxmemory-policy noeviction`):** Stores sessions, `user_sessions:{user_id}` erasure indices (with non-shrinking TTLs), opaque action tokens, idempotency keys, and rate-limit counters. Memory pressure surfaces explicitly as errors instead of silent data loss.
* **Cache instance (`maxmemory-policy volatile-lru`):** Stores only TTL-bounded catalog, stock-band, and courier-tracking cache entries, safely evicting cold keys under memory pressure.

`/readyz` probes both instances independently (`valkey_session` and `valkey_cache` via `ping_valkey`).

## Consequences

### Positive

* Cache spikes never evict active sessions, action tokens, idempotency records, rate-limit counters, or privacy-erasure indices.
* Separate resource sizing, memory alerts, and eviction metrics match each workload's true criticality.
* Failure of the cache instance degrades latency and upstream load gracefully, whereas session state stays isolated and predictable.

### Trade-offs

* Requires provisioning, securing, and monitoring two Valkey instances instead of one.
* Under `noeviction`, exhausting session Valkey memory rejects new writes rather than degrading silently; every key written to the session instance must carry an explicit bounded TTL, backed by proactive memory-utilization alarms and capacity headroom.

## Alternatives Considered

* **Single Valkey instance with `allkeys-lru` / `volatile-lru`:** Minimizes infrastructure count, but risks silent session drops, premature token invalidation, broken idempotency, and rate-limit bypass during traffic spikes.
* **Single Valkey instance with `noeviction`:** Protects session integrity, but allows non-essential cache growth to exhaust memory and take down session writes and logins.
* **PostgreSQL for session/token/rate-limit storage:** Provides durability without a second Valkey cluster, but adds higher read/write latency and connection-pool contention on every chat turn.
