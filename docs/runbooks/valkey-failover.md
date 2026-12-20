# Runbook: Valkey Primary Failover & Memory Exhaustion

* **Scope:** Dual Valkey deployment backing `ecommerce-chatbot`
  * **Session instance (`VALKEY_SESSION_URL`):** `maxmemory-policy noeviction` — stores `session:{session_id}` (`1800s`), `user_sessions:{user_id}` (non-shrinking TTL), SHA-256-hashed `tok_` action tokens (`1800s`), OTP attempts (`900s`), idempotency keys (`120s`), and rate-limit counters (`60/min`).
  * **Cache instance (`VALKEY_CACHE_URL`):** `maxmemory-policy volatile-lru` — stores catalog (`3600s`), stock-band (`45s`), and courier tracking (`180s`) read-through caches.
* **Production Requirement:** Both URLs must use TLS (`valkeys://` or `rediss://`).
* **ADR Reference:** `docs/adr/0004-valkey-noeviction-sessions.md`

## 1. Detection Signals

* **`/readyz` returning `503`:** `entrypoints/container.py` checks `valkey_session` (`ping_valkey`) and `valkey_cache` (`ping_valkey`) independently alongside `postgres` (`SELECT 1`).
* **ALB / ECS churn:** Tasks failing target-group health checks on `/readyz` and restarting or draining.
* **Memory pressure on Session Valkey (`noeviction`):** Write errors (OOM / `maxmemory` rejections) on session CAS writes, `tok_` issuance, idempotency locks, OTP checks, or rate-limit increments, paired with memory-utilization alarms.
* **Cache Valkey degradation (`volatile-lru`):** Rising eviction rate, sudden latency jump on catalog/stock/tracking turns, and increased request load on `CATALOG_API_URL`, `INVENTORY_API_URL`, and `COURIER_API_URL` (possible `ResilientHttpClient` retries or circuit-breaker trips).

## 2. Identify Which Instance Is Impacted

Query `/readyz` directly from an approved network hop or inspect CloudWatch/ECS logs and ElastiCache/Valkey metrics separately for `valkey_session` and `valkey_cache`.

| Impacted Instance | Expected User Impact | Urgency |
| --- | --- | --- |
| **`valkey_cache` only (`volatile-lru`)** | Higher latency and upstream API load; active sessions, tokens, OTPs, and rate limits stay intact. | **Medium (P2)** unless upstream APIs saturate |
| **`valkey_session` (`noeviction`)** | Chat turns, action-token clicks, OTP checks, idempotency, rate limits, and session erasure fail closed; `/readyz` fails. | **High (P1)** |
| **Both instances** | Full degraded/unavailable chat API; check shared VPC, security group, TLS cert, or AZ outage first. | **Critical (P1)** |

## 3. Scenario A — Cache Valkey Failover or Outage

1. Verify `valkey_session` and `postgres` are healthy so you know session integrity is unaffected.
2. Monitor upstream API latency and error rates (`CATALOG_API_URL`, `INVENTORY_API_URL`, `COURIER_API_URL`). `ResilientHttpClient` bounds outbound calls (`1200ms` total deadline, `450ms` initial timeout, `50ms` jittered backoff, `500ms` retry timeout, circuit breaker after `5` failures).
3. Track failover completion in the managed Valkey console (replica promotion / DNS switchover) and watch `/readyz` recover automatically once `ping_valkey` succeeds.
4. Expect a brief cold-cache storm right after recovery: catalog (`3600s`), stock (`45s`), and tracking (`180s`) caches repopulate lazily. Avoid flushing Session Valkey or manually restarting all web tasks simultaneously.
5. Check `worker.message_dlq` / `courier.failed` for any courier worker jobs that failed during the cache outage and let retries/reconciliation clear them once healthy.

## 4. Scenario B — Session Valkey Failover (`noeviction`)

1. Confirm whether failover was triggered by planned maintenance, node crash, AZ event, or memory exhaustion (if OOM, jump to **Scenario C** first so the new primary does not immediately stall again).
2. Confirm the DNS endpoint resolves to the promoted primary and TLS (`valkeys://` / `rediss://`) handshakes succeed.
3. Verify `VALKEY_MAX_CONNECTIONS` (default `50` per pool) is not exhausting server `maxclients` during simultaneous ECS task reconnects.
4. Wait for `/readyz` to turn green (`valkey_session` passing `ping_valkey`). If stuck connections keep failing against the old primary IP, perform a rolling restart of web ECS tasks so connection pools re-resolve cleanly.
5. Assess data impact:
   * If failover preserved replication state, active sessions and tokens resume seamlessly.
   * If data loss occurred, shoppers may need to restart flows (`1800s` TTL) or re-verify guest OTP (`900s` TTL). Re-run `DELETE /v1/privacy/data` smoke tests if an erasure request failed with `503` during failover.

## 5. Scenario C — Session Valkey Memory Exhaustion (`noeviction`)

> **Do NOT switch Session Valkey to `allkeys-lru` or `volatile-lru`.** Per ADR 0004, silent eviction drops active sessions, invalidates `tok_` tokens, breaks idempotency, drops `user_sessions:{user_id}` erasure indices, and resets rate-limit counters.

1. **Relieve pressure immediately:** Scale up the Session Valkey node type / memory headroom in AWS so writes resume.
2. **Audit key growth (read-only/sampled — avoid blocking `KEYS *` in production):**
   * Use `SCAN` with bounded `COUNT` or memory stats tooling to identify dominant prefixes (`session:`, `user_sessions:`, token keys, rate-limit keys, idempotency keys).
   * Check for keys missing a TTL (`TTL < 0`), which permanently leak under `noeviction`.
   * Check whether a traffic/bot spike or misconfigured `SESSION_TTL_SECONDS` / `IDEMPOTENCY_TTL_SECONDS` / `RATE_LIMIT_PER_SESSION_PER_MIN` drove sudden growth.
3. **Contain abusive traffic** at WAF/ALB if key growth is caused by automated session creation.
4. **Fix any missing-TTL bug** via code fix/rollback rather than bulk `FLUSHALL` / `FLUSHDB` (flushing destroys live rate limits, OTP locks, and `user_sessions:{user_id}` erasure indices).

## 6. Recovery Verification Checklist

- [ ] `/readyz` returns `200` across all ECS web targets (`valkey_session`, `valkey_cache`, `postgres`).
- [ ] Complete one synthetic chat turn and button click (exercises CAS session save + `tok_` opaque token issue/lookup).
- [ ] Confirm `worker.poll_error` and `courier.failed` rates returned to baseline.
- [ ] Confirm memory headroom, eviction count (0 on session), and replication lag are healthy on both clusters.
- [ ] Retry or reconcile any pending privacy erasure requests (`DELETE /v1/privacy/data`) that errored during the window.
