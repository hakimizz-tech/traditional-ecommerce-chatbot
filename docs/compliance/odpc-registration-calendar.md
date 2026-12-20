# ODPC Registration & Compliance Operations Calendar

* **Project:** `ecommerce-chatbot`
* **Authority:** Office of the Data Protection Commissioner (ODPC), Kenya
* **Policy Version:** `2026-12`
* **Last Updated:** 2026-12-20

> **Verification Note:** Confirm current registration fee tiers, statutory certificate validity periods, exemption thresholds, and exact breach-notification timelines directly on the official ODPC portal and with legal counsel before entering fixed compliance dates below.

## 1. Registration Record (Populate Upon Filing)

| Field | Value |
| --- | --- |
| Legal Entity Name | TBD |
| Registration Role (Data Controller / Data Processor) | TBD — verify classification with legal (typical storefront owner: Controller) |
| ODPC Certificate Number | Pending |
| Registered Processing Categories | Customer support chat, consent records, restock/delivery alerts, OTP verification, redacted transcripts |
| Designated DPO / Privacy Contact | TBD |
| Initial Registration Date | TBD |
| Certificate Expiry Date | TBD |
| Renewal Submission Lead Time | Submit renewal well ahead of expiry (set reminder at T-90, T-60, and T-30 days) |
| Transfer Safeguards Filed / Documented | AWS `af-south-1`, SMS OTP provider, courier integrations (Pending) |
| Fee Tier & Receipt Reference | Verify current ODPC Registration Regulations schedule on portal |

## 2. Recurring Compliance Cadence

| Frequency | Task | Owner | Repo / System Reference |
| --- | --- | --- | --- |
| **Daily / Automated** | Verify scheduled transcript purge ran cleanly and alerted on errors | Ops / On-call | `chatbot retention purge` (default 90-day cutoff on `chat_transcripts`) |
| **Daily / Automated** | Monitor DLQ depth, `worker.message_dlq`, `otp_locked`, and session Valkey memory alarms | Ops / On-call | CloudWatch / `WORKER_MAX_RECEIVE_COUNT=5` |
| **Weekly** | Triage any unresolved `DELETE /v1/privacy/data` escalations or manual DSR requests (handoffs / downstream OMS) | Support / Privacy | `routes/privacy.py` & `ConsentService` |
| **Monthly** | Review `SMS_DAILY_CAP` hits, `otp_locked` spikes, and `webhook.verification_failed` trends | Ops / Security | Structured logs (`chatbot.http.webhooks`, `chatbot.worker`) |
| **Quarterly** | Rotate `WEBHOOK_HMAC_SECRET_CURRENT` -> `PREVIOUS` (and confirm `ALLOWED_WEBHOOK_PROVIDERS` matches active couriers) | Security / Ops | `config/settings.py`, ECS Secrets |
| **Quarterly** | Audit IAM permissions, CloudWatch log retention settings, Valkey TLS policies, and RDS backup retention | Cloud Ops | AWS ECS / RDS / Valkey / CloudWatch |
| **Quarterly** | Review `docs/compliance/ropa-summary.md` and `dpia-checklist.md` against newly added features or vendors | Engineering + DPO | `docs/compliance/` |
| **Semi-Annual** | Re-run flow copy/PII validation and verify privacy notice matches `POLICY_VERSION` | Engineering + Product | `chatbot flows validate`, `POLICY_VERSION` |
| **Annual** | Conduct full privacy/security tabletop (breach notification + secret compromise + DSR export/delete drill) | Security + Legal + Eng | Runbooks & `X-Request-ID` tracing |
| **T-90 / T-60 / T-30 Days Before Expiry** | Verify registered processing particulars, pay renewal fee on ODPC portal, archive renewed certificate, update Section 1 | DPO / Legal | Official ODPC portal |

## 3. Change Triggers Requiring Immediate Update

Update `ropa-summary.md`, `dpia-checklist.md`, and (where required) your ODPC registration particulars **before** deploying any of the following changes:

* **New data category or `ConsentPurpose`:** Expanding beyond `RESTOCK_ALERT` and `DELIVERY_UPDATE`, or adding a `user_id` column to `chat_transcripts`.
* **New outbound vendor:** Wiring a concrete `NotificationPort` (email, WhatsApp, push) into `entrypoints/worker.py`, or switching SMS OTP providers.
* **New courier webhook integration:** Adding a new provider slug to `ALLOWED_WEBHOOK_PROVIDERS`.
* **Region or infrastructure change:** Moving `AWS_REGION` away from `af-south-1` or introducing external LLM/analytics processors.
* **Retention change:** Adjusting the `chatbot retention purge` window, `SESSION_TTL_SECONDS`, `OTP_TTL_SECONDS`, or CloudWatch log-group expiry.
* **Policy or flow version bump:** Changing privacy notice terms (`POLICY_VERSION`) or adding data-collection steps under a new `ACTIVE_FLOW_VERSION`.

## 4. Incident & Breach Escalation Timeline (Internal Template)

| Step | Action | System / Evidence |
| --- | --- | --- |
| **1. Detect & Contain** | Rotate affected secrets (`WEBHOOK_HMAC_SECRET_*`, `OTP_HMAC_SECRET`, JWT keys), revoke affected sessions/tokens (`revoke_for_session`), pause failing worker queues if needed | ECS Secrets, `ValkeyTokenStore`, `WORKER_QUEUES` |
| **2. Scope & Triage** | Pull correlated events using `X-Request-ID`, `message_id`, and 12-char SHA-256 `user_ref` (do not dump raw payloads into tickets) | CloudWatch Logs, `webhook_events.body_hash` |
| **3. Notify DPO / Legal** | Escalate immediately with affected data categories, approximate record count, containment status, and timestamps | Internal incident channel |
| **4. External Notification** | DPO / Legal assesses severity and submits any required ODPC and data-subject notifications within the current statutory KDPA deadline | Confirm exact deadline with legal counsel |
| **5. Post-Incident Review** | Record corrective actions, update `dpia-checklist.md`, and archive evidence for audit readiness | `docs/compliance/` |
