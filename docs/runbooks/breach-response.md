# Runbook: Personal Data Breach & Credential Compromise Response

* **Scope:** `ecommerce-chatbot` (Web API, SQS workers, CLI tasks, PostgreSQL, Valkey, SQS/DLQs, SMS/courier secrets)
* **Policy Version:** `2026-12`
* **Compliance Reference:** `docs/compliance/ropa-summary.md`, `docs/compliance/dpia-checklist.md`, `docs/compliance/odpc-registration-calendar.md`

> **Verification Note:** Confirm current statutory Kenya Data Protection Act (KDPA) and ODPC breach-notification deadlines directly with legal counsel and the DPO during escalation. Do not wait for full forensic certainty before starting containment.

## 1. Trigger Conditions

Activate this runbook upon any confirmed or suspected:

* Exposure of production secrets (`WEBHOOK_HMAC_SECRET_CURRENT`, `WEBHOOK_HMAC_SECRET_PREVIOUS`, `OTP_HMAC_SECRET`, `JWT_PUBLIC_KEY` / signing key, `DATABASE_URL`, or Valkey TLS credentials).
* Unauthorized access to PostgreSQL (`consent_records`, `restock_subscriptions`, `chat_transcripts`, `handoff_tickets`, `webhook_events`), Valkey, SQS DLQs, or CloudWatch Logs.
* Unredacted PII appearing in structured logs, error responses, tickets, or external notifications (bypass of `security/pii.py` or `JsonLogFormatter`).
* Wrongful-recipient notifications (`restock_alert` or `delivery_update` sent to the wrong `user_id` or channel).
* Malicious or unauthorized data modification / session takeover across `POST /v1/chat/...`, `GET /v1/privacy/export`, or `DELETE /v1/privacy/data`.

## 2. Immediate Containment (First Actions)

1. **Declare the incident** in your internal incident channel and notify the Engineering Lead, Security/Cloud Ops, and DPO/Legal immediately. Assign an Incident Commander (IC).
2. **Preserve evidence before mutating state:** Record UTC timestamps, affected container image tags (`ACTIVE_FLOW_VERSION` / ECS task revision), and suspect `X-Request-ID` values. Export relevant CloudWatch log excerpts to a restricted incident store.
3. **Contain compromised entry points or credentials:**
   * **Webhook HMAC leak:** Generate a new secret, set it as `WEBHOOK_HMAC_SECRET_CURRENT`, temporarily place the old valid key (if a partner has not yet rotated) in `WEBHOOK_HMAC_SECRET_PREVIOUS` — or clear `WEBHOOK_HMAC_SECRET_PREVIOUS` immediately if the old secret is actively abused — and redeploy web tasks. Verify `ALLOWED_WEBHOOK_PROVIDERS` contains only approved courier slugs.
   * **OTP HMAC leak:** Rotate `OTP_HMAC_SECRET` and redeploy. Existing in-flight OTP hashes immediately fail verification safely (maximum 15-minute user disruption at `OTP_TTL_SECONDS=900`).
   * **JWT / Auth key leak:** Rotate the upstream issuer signing key and update `JWT_PUBLIC_KEY` or `JWKS_URL` on web tasks.
   * **Active session compromise:** Revoke compromised sessions in Session Valkey (`session:{session_id}`), remove entries from `user_sessions:{user_id}`, and revoke associated `tok_` action tokens via `ValkeyTokenStore.revoke_for_session` (batches of `500`).
   * **Outbound misdelivery / runaway consumer:** Pause the affected queue by updating `WORKER_QUEUES` (for example `WORKER_QUEUES=courier` to halt `events` processing) or scaling worker ECS desired count to `0` until root cause is fixed.
   * **Bad deploy regression:** Redeploy the previous known-good immutable container image tag (do not deploy mutable `latest`).
4. **Lock down access:** Revoke suspect IAM credentials, restrict access to SQS DLQs (`courier-events-dlq`, `chat-events-dlq`), and confirm `/docs`, `/redoc`, and `/openapi.json` remain disabled (`APP_ENV=production`).

## 3. Scoping & Forensics

Keep raw PII, phone numbers, OTPs, and raw webhook bodies **out** of incident tickets and chat threads.

* **Trace correlation:** Search CloudWatch JSON logs using `X-Request-ID` (`request_id`), `message_id`, and `event_id`.
* **User scoping:** Compute the 12-character truncated SHA-256 `user_ref` prefix matching `routes/privacy.py` and `events_consumer.py` when querying `privacy.export_requested`, `privacy.data_deleted`, `events.restock_failed`, or `events.delivery_update_failed`.
* **Webhook integrity:** Compare suspected deliveries against `webhook_events.event_id`, `provider`, and `body_hash` (note: raw webhook bodies are intentionally not persisted in PostgreSQL).
* **Log redaction audit:** Inspect flagged log lines to confirm `otp`, `phone`, and `email` were masked by `JsonLogFormatter` / `security/pii.py`. If raw values leaked, note the affected CloudWatch log group, time window, and retention policy for remediation.
* **Known storage scope caveats:**
  * `chat_transcripts` stores `redacted_payload` and has **no `user_id` column**; automated cleanup uses `chatbot retention purge` (default 90-day cutoff).
  * `handoff_tickets` and downstream OMS/SMS/courier logs require manual scoping outside `DELETE /v1/privacy/data`.
  * `Valkey` cache (`VALKEY_CACHE_URL`) holds ephemeral catalog, stock-band, and tracking snapshots (`45s`–`3600s` TTLs).

## 4. Assessment & Notification

1. Hand the scoping brief to **DPO / Legal Counsel** with: UTC detection/start/containment timestamps, affected data categories (per `docs/compliance/ropa-summary.md`), approximate affected user/record count, whether plaintext vs. hashed/redacted data was exposed, and containment status.
2. DPO / Legal determines whether statutory **ODPC** and **data-subject notifications** are triggered and manages submission within the current KDPA deadline confirmed by counsel.
3. If an external sub-processor (AWS `af-south-1`, SMS gateway, courier platform, or future `NotificationPort` vendor) is involved, coordinate disclosure per the signed DPA.

## 5. Recovery & Post-Incident Actions

* Confirm `/readyz` returns `200` on web tasks (`valkey_session`, `valkey_cache`, `postgres`) and monitor `http.server_error`, `webhook.verification_failed`, `otp_locked`, and `worker.message_dlq`.
* Remove any temporary emergency override once verified stable.
* Complete a blameless post-incident review covering root cause, detection gap, containment time, and preventive tasks.
* Update `docs/compliance/dpia-checklist.md` and `docs/compliance/ropa-summary.md` if controls, retention windows, or vendors changed, and record evidence for compliance audits.
