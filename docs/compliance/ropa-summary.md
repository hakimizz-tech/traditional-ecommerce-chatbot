# Record of Processing Activities (ROPA) Summary

* **Project:** `ecommerce-chatbot`
* **Framework:** Kenya Data Protection Act, 2019 (KDPA)
* **Policy Version:** `2026-12` (`POLICY_VERSION`)
* **Flow Version:** `2026.12.1` (`ACTIVE_FLOW_VERSION`)
* **Last Updated:** 2026-12-20
* **Legal Entity / DPO / ODPC Reg. No.:** Pending legal verification (populate before production launch)

This document summarizes personal data and operational records processed by the chatbot service across PostgreSQL, dual Valkey instances, AWS SQS, external HTTP integrations, and structured logs.

## 1. Processing Activities Inventory

| Activity | Data Subjects | Data Categories / Fields | Source | Storage / System | Default Retention | Purpose & Basis (Confirm with Legal) |
| --- | --- | --- | --- | --- | --- | --- |
| Active chat session state | Storefront visitors & logged-in customers | `session_id`, optional `user_id`, `locale` (EN/SW), `flow_version`, `current_node`, `history`, `context`, optional `auth_scope` (`guest_order_id`, `otp_verified_at`), strike/retry counts, `last_active` | `POST /v1/chat/...` (`ChatEventRequest`) | Session Valkey (`session:{session_id}`, `noeviction`, TLS in prod) | `1800s` (`SESSION_TTL_SECONDS`, sliding TTL) | Core conversational navigation & order support (contract / legitimate interest) |
| Session-to-user erasure index | Authenticated customers | Mapping of `user_id` to active `session_id` set | `ValkeySessionStore.save_with_cas` | Session Valkey (`user_sessions:{user_id}`, `noeviction`, TLS in prod) | Non-shrinking TTL matched to session (`>= 1800s`), removed on erasure | Enable complete active-session revocation & deletion on `DELETE /v1/privacy/data` (legal obligation) |
| Opaque action tokens | Chat users | `tok_` URL-safe token (only **SHA-256 hash** stored in Valkey) mapped to session action metadata | Chat turn rendering | Session Valkey (`ValkeyTokenStore`, `noeviction`, TLS in prod) | `1800s` default; revoked in batches of `500` on reset/erasure | CSRF/tamper-resistant button actions (security / contract) |
| Guest order OTP verification | Guest shoppers tracking orders | HMAC-SHA256 hash of OTP (`OTP_HMAC_SECRET`; raw OTP never stored), attempt counts, phone/IP rate-limit counters | Guest verification flow + SMS delivery | Session Valkey (`noeviction`) & outbound SMS provider | `900s` (`OTP_TTL_SECONDS`); max `3` attempts (`OTP_MAX_ATTEMPTS`); `5`/hr phone, `20`/hr IP | Order ownership verification & abuse prevention (contract / security) |
| Rate limiting & idempotency | Chat & API callers | `session_id` / `user:{user_id}` counters, request idempotency keys | HTTP middleware & routes | Session Valkey (`noeviction`) | Rate limit: `60/min` (`RATE_LIMIT_PER_SESSION_PER_MIN`); Idempotency: `120s` (`IDEMPOTENCY_TTL_SECONDS`) | Service availability, duplicate suppression & abuse control (legitimate interest) |
| Consent ledger | Customers granting/withdrawing consent | `user_id` (`<= 128` chars), `purpose` (`RESTOCK_ALERT`, `DELIVERY_UPDATE`), `granted_at`, `withdrawn_at`, `policy_version`, `channel` (`<= 32` chars) | `POST /v1/consent` / withdrawal endpoint (`ConsentService`) | PostgreSQL (`consent_records`) | Retained until withdrawal/erasure via `DELETE /v1/privacy/data` (confirm statutory proof-retention policy with legal) | Track opt-in/opt-out state & policy version (consent / legal obligation) |
| Restock alert subscriptions | Customers subscribed to SKU alerts | `user_id`, `sku`, optional `variant`, `channel`, notification status (`sub_id`) | Chat restock flow & `EventsConsumer` | PostgreSQL (`restock_subscriptions`) | Until notified, unsubscribed, or erased via `DELETE /v1/privacy/data` | Send requested back-in-stock notifications (consent) |
| Redacted chat transcripts | Chat users | `session_id`, `node_id`, `flow_version`, `sender`, `redacted_payload` (masked via `security/pii.py`), `created_at` — **no `user_id` column** | `ChatService` (`PostgresTranscriptRepository`) | PostgreSQL (`chat_transcripts`) | **90 days** default via `chatbot retention purge` | Troubleshooting, flow quality & operational auditing (legitimate interest) |
| Agent handoff tickets | Escalated customers | `ticket_id`, `session_id`, `reason`, `status`, `created_at` | Chat escalation flow | PostgreSQL (`handoff_tickets`) | Define explicit ticket purge schedule with legal/support ops | Customer support escalation (contract / legitimate interest) |
| Courier webhook audit | Couriers & tracked parcels | `event_id` (`<= 128` chars), `provider` (`<= 64` chars), `body_hash`, `received_at`, `processed_at` — **no raw webhook body stored** | `POST /webhooks/courier/{provider}` -> SQS -> `CourierEventConsumer` | PostgreSQL (`webhook_events`) & SQS `courier-events` / DLQ | Confirm retention period with ops/legal (hash-only dedup record) | Webhook deduplication & delivery tracking integrity (contract / security) |
| Read-through cache | Non-personal product/stock + order tracking snapshots | Catalog items, stock bands, courier tracking status | Catalog, Inventory, Courier APIs | Cache Valkey (`volatile-lru`, TLS in prod) | Catalog `3600s`, Stock `45s`, Tracking `180s` | Latency & upstream load reduction (legitimate interest) |
| Operational & analytics logs | All traffic (pseudonymized) | `request_id` (`X-Request-ID`), `event_type`, `node_id`, `flow_version`, `provider`, `message_id`, truncated SHA-256 `user_ref` (12 hex chars) | HTTP handlers, queue consumers, worker (`StructuredLogMetrics`) | CloudWatch Logs / stdout JSON | Confirm CloudWatch log-group retention (recommend `<= 30-90` days) | Diagnostics, reliability & incident response (legitimate interest) |

## 2. Recipients, Sub-Processors & Cross-Border Transfers

Verify signed Data Processing Agreements (DPAs) and applicable KDPA cross-border transfer safeguards before production go-live:

* **AWS Infrastructure (default region `af-south-1`, Cape Town):** ECS Fargate compute, ALB, RDS/PostgreSQL, Valkey, SQS (`courier-events`, `chat-events`, and DLQs), CloudWatch Logs. Because `af-south-1` is outside Kenya, document the applicable cross-border transfer mechanism under the KDPA prior to processing Kenyan resident data in production.
* **Internal / Upstream Commerce APIs:** Catalog (`CATALOG_API_URL`), Inventory (`INVENTORY_API_URL`), Order Management (`OMS_API_URL`), and Courier APIs (`COURIER_API_URL`). Restrict accepted webhook senders via `ALLOWED_WEBHOOK_PROVIDERS` in production.
* **SMS Gateway Provider:** Receives recipient phone numbers and ephemeral OTP messages (capped at `SMS_DAILY_CAP=1000` by default). Confirm provider identity, region, DPA, and log-retention settings.
* **Outbound Notification Adapter (`NotificationPort`):** Currently optional/`None` in `entrypoints/worker.py`. Update this ROPA before wiring any email, WhatsApp, or push delivery vendor.

## 3. Technical Security Safeguards in Codebase

* **PII masking & minimization:** `src/chatbot/security/pii.py` (`redact_text`, `mask_phone`), `redacted_payload` transcript storage, hash-only `webhook_events.body_hash`, and truncated SHA-256 `user_ref` in privacy/consumer logs.
* **Cryptographic controls:** TLS enforced for both Valkey URLs (`valkeys://` or `rediss://`) in production; SHA-256-hashed opaque `tok_` action tokens; HMAC-SHA256 OTP hashing (`OTP_HMAC_SECRET`); HMAC-SHA256 webhook verification with key rotation (`WEBHOOK_HMAC_SECRET_CURRENT` / `PREVIOUS`) and `300s` replay skew limit.
* **Boundary & cache hardening:** Strict Pydantic `extra="forbid"` schemas, control-character stripping, `MAX_WEBHOOK_BODY_BYTES=20_480`, `Cache-Control: no-store, private` and `Pragma: no-cache` on privacy endpoints, `Cache-Control: no-store` on error envelopes, and automatic suppression of `/docs`, `/redoc`, and `/openapi.json` when `APP_ENV=production`.
* **Secrets & separation of duties:** Environment-driven Twelve-Factor config (`config/settings.py`) blocks default dev secrets and missing JWT configuration (`JWT_PUBLIC_KEY` or `JWKS_URL`) at startup in production.

## 4. Data Subject Rights Coverage & Known Gaps

* **Access / Export (`GET /v1/privacy/export`):** Authenticated via `require_user_id`; returns stored `consent_records` for the caller. Does not currently bundle `restock_subscriptions` or `handoff_tickets` — confirm with legal whether export scope should expand before pilot.
* **Erasure (`DELETE /v1/privacy/data`):** Authenticated via `require_user_id`; deletes `consent_records` and `restock_subscriptions`, revokes session action tokens, deletes ownership-verified active Valkey sessions (`user_sessions:{user_id}` plus optional validated `X-Session-Id`), and clears the user session index.
* **Known Gap — `chat_transcripts`:** Has no `user_id` column, so historical redacted transcripts are not deleted per user on `DELETE /v1/privacy/data`; they expire via the scheduled `chatbot retention purge` job (default 90 days).
* **Known Gap — `handoff_tickets` & external systems:** Handoff tickets (`handoff_tickets`), downstream OMS/CRM records, and CloudWatch log backups are not cascaded by `DELETE /v1/privacy/data`. Define manual/automated erasure runbooks before go-live.
* **Known Gap — `consent_records` audit vs. erasure:** Confirm with legal whether withdrawn consent timestamps must be retained as proof of compliance or purged immediately as currently implemented.
