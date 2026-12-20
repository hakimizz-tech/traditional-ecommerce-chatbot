# Data Protection Impact Assessment (DPIA) Checklist

* **Project:** `ecommerce-chatbot`
* **Scope:** Pilot and production readiness under the Kenya Data Protection Act, 2019 (KDPA)
* **Policy Version:** `2026-12`
* **Status:** Draft — Pending DPO / Legal Review

Use this checklist before pilot launch and re-run it whenever a new channel, personal data field, `ConsentPurpose`, external vendor, or AWS region is introduced.

## 1. Necessity, Proportionality & Scope

- [ ] Confirm business controller entity name, contact details, and appointed Data Protection Officer (DPO) / privacy contact.
- [ ] Document the lawful basis for every activity listed in `docs/compliance/ropa-summary.md` (contract, consent, legitimate interest, legal obligation).
- [ ] Verify data minimization across `ChatEventRequest`, `chat_transcripts`, `handoff_tickets`, and `webhook_events` (confirm no unneeded names, physical addresses, or payment details are persisted).
- [ ] Review whether `ConsentPurpose` (`RESTOCK_ALERT`, `DELIVERY_UPDATE`) covers all planned outbound notifications and verify explicit opt-in UX copy in both English and Swahili (`chatbot flows validate`).
- [ ] Publish an accurate privacy notice matching `POLICY_VERSION` (`2026-12`) linked inside the storefront widget / chat welcome flow.

## 2. Technical Controls Verification (Engineering Gate)

- [x] Dual Valkey separation implemented (`noeviction` for sessions/tokens/indices/rate limits vs. `volatile-lru` for caches; see ADR 0004).
- [x] Production startup guards block plaintext Valkey URLs, missing `JWT_PUBLIC_KEY`/`JWKS_URL`, and placeholder `WEBHOOK_HMAC_SECRET_CURRENT` / `OTP_HMAC_SECRET` values.
- [x] Opaque action tokens use `tok_` prefix with SHA-256-only storage and batched revocation (`500`/batch).
- [x] Raw OTPs never stored (HMAC-SHA256 hashed, `900s` TTL, max `3` attempts, phone/IP rate limits, `SMS_DAILY_CAP`).
- [x] Courier webhook signature verification enforces HMAC-SHA256, `300s` replay window, key rotation, `20_480`-byte body cap, and optional `ALLOWED_WEBHOOK_PROVIDERS` allowlist.
- [x] Inbound HTTP schemas enforce `extra="forbid"`, trim/reject whitespace-only `session_id` and `channel`, and strip control characters; `/docs`, `/redoc`, and `/openapi.json` disable automatically in production.
- [x] Privacy endpoints set `Cache-Control: no-store, private` and `Pragma: no-cache`; logs use 12-char SHA-256 `user_ref` rather than raw `user_id` and cap unknown event metric tags to `{"event_type": "unknown"}`.
- [x] Queue consumers reject malformed/oversized envelopes (`> 262_144` bytes), avoid raw payload logging, and preserve `X-Request-ID` trace correlation for incident triage.
- [ ] Configure `ALLOWED_WEBHOOK_PROVIDERS` in production environment variables to the exact approved courier slug list.
- [ ] Verify PostgreSQL encryption at rest (KMS), TLS-in-transit enforcement (`sslmode=verify-full` / asyncpg SSL), and automated backup retention windows align with deletion commitments.
- [ ] Configure ECS task IAM roles with least-privilege access to only the required SQS queues, DLQs, Secrets Manager entries, and CloudWatch log groups.
- [ ] Set CloudWatch log-group retention period and verify alarms on `worker.message_dlq`, `otp_locked`, and session Valkey memory usage.
- [ ] Schedule automated `chatbot retention purge` execution (EventBridge / ECS scheduled task) and verify alerting on purge failure.

## 3. Data Subject Rights & Lifecycle Gaps

- [ ] Decide whether `GET /v1/privacy/export` must also return active `restock_subscriptions` and `handoff_tickets` (currently returns `consent_records` only).
- [ ] Approve handling of `chat_transcripts` during `DELETE /v1/privacy/data` (currently no `user_id` column; purged solely by the 90-day `chatbot retention purge` job).
- [ ] Define retention period and erasure workflow for `handoff_tickets` and `webhook_events`.
- [ ] Confirm with legal whether `consent_records` deletions on `DELETE /v1/privacy/data` require retaining an anonymized withdrawal/erasure proof record.
- [ ] Confirm SLA and escalation owner for manual DSRs covering external systems (OMS, courier platforms, SMS provider, backup snapshots).
- [ ] Document whether `session_id` revocation via `X-Session-Id` header handles guest-only (unauthenticated) erasure inquiries safely without enabling unauthorized session termination.

## 4. Cross-Border Transfers & Third-Party Risk

- [ ] Document transfer impact assessment and KDPA safeguard for hosting compute/data in AWS `af-south-1` (Cape Town).
- [ ] Collect signed DPAs and verify retention/logging terms for the SMS OTP gateway, every courier in `ALLOWED_WEBHOOK_PROVIDERS`, and any future `NotificationPort` vendor.
- [ ] Confirm SQS DLQ retention periods (`courier-events-dlq`, `chat-events-dlq`) and restrict operator access to dead-letter payload inspection.
- [ ] Review whether raw SQS dead-letter bodies contain order/delivery metadata requiring shorter DLQ expiry.

## 5. Incident & Breach Readiness

- [ ] Verify runbook for revoking compromised credentials (`WEBHOOK_HMAC_SECRET_CURRENT`/`PREVIOUS` rotation, `OTP_HMAC_SECRET` rotation, `JWT_PUBLIC_KEY`/JWKS rotation).
- [ ] Verify runbook for tracing affected requests via `X-Request-ID` and `user_ref` across web and worker logs.
- [ ] Document statutory breach assessment and ODPC / data-subject notification timelines confirmed by legal counsel.
- [ ] Run one tabletop drill covering a leaked webhook secret and a wrongful-recipient notification event before full production launch.

## 6. Residual Risk & Sign-Off

| Area | Residual Risk (Low / Med / High) | Mitigation / Owner | Target Date | Status |
| --- | --- | --- | --- | --- |
| `chat_transcripts` lacks `user_id` for immediate per-user erasure | Pending | Rely on 90-day automated purge or add pseudonymous user ref | TBD | Pending |
| `af-south-1` cross-border hosting & SMS/courier DPAs | Pending | Legal / InfoSec DPA review | TBD | Pending |
| `handoff_tickets` & `webhook_events` purge automation | Pending | Add retention policy & scheduled cleanup | TBD | Pending |
| Outbound `NotificationPort` vendor selection | Pending | Complete vendor privacy review before wiring in `worker.py` | TBD | Pending |
| `ALLOWED_WEBHOOK_PROVIDERS` production allowlist | Pending | Ops to set exact courier slugs in ECS task env | TBD | Pending |

| Role | Name | Decision | Date |
| --- | --- | --- | --- |
| Engineering Lead | TBD | Pending | TBD |
| Data Protection Officer / Privacy Lead | TBD | Pending | TBD |
| Legal Counsel | TBD | Pending | TBD |
| Security / Cloud Ops | TBD | Pending | TBD |
