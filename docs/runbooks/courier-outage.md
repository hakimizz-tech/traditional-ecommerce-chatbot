# Runbook: Courier API Outage, Webhook Failures & DLQ Backlog

* **Scope:** `POST /webhooks/courier/{provider}` -> SQS (`COURIER_QUEUE_URL` / `COURIER_DLQ_URL`) -> `CourierEventConsumer` -> `CourierSyncService` -> PostgreSQL (`webhook_events`) + Cache Valkey (`180s` tracking TTL) + `HttpCourierClient` (`COURIER_API_URL`)
* **Resilience Settings (`config/settings.py`):** `REQUEST_DEADLINE_MS=1200`, `INTEGRATION_TIMEOUT_MS=450`, `INTEGRATION_BACKOFF_MS=50`, `INTEGRATION_RETRY_TIMEOUT_MS=500`, circuit breaker trips after `5` consecutive failures.
* **Webhook Limits:** `MAX_WEBHOOK_BODY_BYTES=20_480`, `WEBHOOK_MAX_SKEW_SECONDS=300`, optional `ALLOWED_WEBHOOK_PROVIDERS`.

## 1. Detection Signals

* **Inbound webhook errors (`routes/webhooks.py`):**
  * `401` with `webhook.verification_failed` (bad HMAC, expired timestamp beyond `300s`, secret mismatch).
  * `404` (`Unknown webhook provider` — slug missing from `ALLOWED_WEBHOOK_PROVIDERS`).
  * `413` (`> 20_480` bytes) or `415` (`Content-Type` not `application/json`).
  * `503` (SQS publisher unconfigured or unavailable in production).
* **Queue / worker errors (`courier_consumer.py` & `entrypoints/worker.py`):**
  * `courier.invalid_message` / metric `courier.invalid` (malformed envelope, missing/invalid `event_id`, bad `provider` slug, non-object `body`, or payload `> 262_144` bytes).
  * `courier.ingest_failed` / metric `courier.failed` (DB, cache, or upstream courier API failure; exception propagates so message stays in-flight).
  * `worker.message_rejected` (consumer returned `False`) or `worker.message_error`.
  * `worker.message_dlq_eligible` / `worker.message_dlq_routed` / metric `worker.message_dlq` when `ApproximateReceiveCount >= WORKER_MAX_RECEIVE_COUNT` (default `5`).
  * `worker.poll_error` or `worker.dlq_send_failed`.
* **Upstream API outage:** Spikes in `429` / `5xx` retries, circuit breaker opening after `5` failures, and stale tracking responses in chat.

## 2. Triage: Classify the Failure Mode

1. **Check webhook ingestion first** (CloudWatch logs for `chatbot.http.webhooks`):
   * Spikes in `webhook.verification_failed` -> check partner clock skew (`> 300s`) or secret mismatch (Section 3).
   * Spikes in `404` -> verify the provider slug is in `ALLOWED_WEBHOOK_PROVIDERS` (lowercased, matching `\A[a-z0-9][a-z0-9_\-]{0,63}\Z`).
   * Spikes in `413`/`415`/`400` -> partner changed payload size, content type, or `event_id` format (`X-Event-Id` header vs. body `event_id` conflict).
2. **Check SQS worker health** (CloudWatch logs for `chatbot.worker` and `chatbot.courier_consumer`):
   * `worker.poll_error` -> check IAM permissions, SQS endpoint/region (`AWS_REGION=af-south-1`), and queue URLs.
   * `courier.invalid_message` with `reason` field -> inspect producer envelope format; do **not** blind-replay malformed messages until the producer bug is fixed.
   * `courier.ingest_failed` with `error_type` -> check `postgres` / `valkey_cache` health on `/readyz` and upstream `COURIER_API_URL` status.
3. **Check upstream courier status:** Confirm provider status page / API latency. Because `ResilientHttpClient` trips its circuit breaker after `5` failures and bounds calls to `1200ms`, the chatbot stays responsive even while courier calls degrade.

## 3. Secret Rotation / Mismatch Procedure (`WEBHOOK_HMAC_SECRET_*`)

Use zero-downtime dual-secret overlap (`current` + `previous`):

1. Place the outgoing secret in `WEBHOOK_HMAC_SECRET_PREVIOUS`.
2. Set the new secret in `WEBHOOK_HMAC_SECRET_CURRENT`.
3. Roll out web ECS tasks and confirm `webhook.verification_failed` stops immediately (verification accepts either secret within the `300s` replay window).
4. Once the courier confirms signing solely with the new secret (and after waiting past any in-flight retry window), clear `WEBHOOK_HMAC_SECRET_PREVIOUS` and redeploy web tasks.

## 4. Dead-Letter Queue (`COURIER_DLQ_URL`) Handling

Note the worker DLQ behavior:

* When `WORKER_DIRECT_DLQ_FORWARD=false` (default on AWS), SQS `RedrivePolicy` moves exhausted messages automatically after `maxReceiveCount`.
* When `WORKER_DIRECT_DLQ_FORWARD=true` (LocalStack / queues without RedrivePolicy), `worker.py` explicitly forwards exhausted messages to `dlq_url` (preserving `X-Request-ID`, `SourceQueue`, `ReceiveCount`, and `FailureReason`) before deleting the source copy.

**Before redriving `COURIER_DLQ_URL` -> `COURIER_QUEUE_URL`:**

1. Fix the underlying outage, bug, or DB issue first and confirm `/readyz` is healthy.
2. Sample a small subset of DLQ messages under restricted operator access (do **not** paste raw payloads into public tickets or logs).
3. Separate **transient-failure messages** (safe to redrive) from **poison/schema-invalid messages** (`courier.invalid_message` — quarantine or rebuild after fixing the producer).
4. Redrive in controlled batches so you do not overwhelm `COURIER_API_URL` or PostgreSQL connections (`DB_POOL_SIZE=10`, `DB_MAX_OVERFLOW=20`). Duplicate deliveries are deduplicated by `webhook_events.event_id` and `body_hash`.
5. Monitor `courier.ingested`, `courier.failed`, `worker.message_dlq`, and DLQ depth until drained.

## 5. Reconciling Missed Shipment Updates

After an extended webhook drop or courier API outage, run the CLI reconciliation command against the affected tracking numbers (from a task/host with `DATABASE_URL`, `VALKEY_CACHE_URL`, `COURIER_API_URL`, and SQS settings configured):

```bash
# Single or multiple explicit tracking numbers
chatbot courier reconcile -t TRK123456 -t TRK789012

# From a newline-delimited file or JSON array file
chatbot courier reconcile -f affected-tracking.txt

# From standard input
cat affected-tracking.txt | chatbot courier reconcile -
