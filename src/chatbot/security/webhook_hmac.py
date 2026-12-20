from __future__ import annotations

import hashlib
import hmac
import time


class WebhookVerificationError(ValueError):
    pass


def compute_webhook_signature(raw_body: bytes, timestamp: str, secret: str) -> str:
    signed_payload = f"{timestamp}.".encode("utf-8") + raw_body
    return hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()


def verify_webhook_signature(
    raw_body: bytes,
    signature_header: str,
    timestamp_header: str,
    current_secret: str,
    previous_secret: str = "",
    max_skew_seconds: int = 300,
    max_body_bytes: int = 20_480,
    now_epoch: float | None = None,
) -> None:
    if len(raw_body) > max_body_bytes:
        raise WebhookVerificationError(f"Webhook body exceeds {max_body_bytes} bytes")

    if not signature_header or not timestamp_header:
        raise WebhookVerificationError("Missing webhook signature or timestamp header")

    try:
        ts = int(timestamp_header.strip())
    except ValueError as exc:
        raise WebhookVerificationError("Invalid webhook timestamp header") from exc

    current_time = time.time() if now_epoch is None else now_epoch
    if abs(current_time - ts) > max_skew_seconds:
        raise WebhookVerificationError("Webhook timestamp outside allowed skew window")

    provided = signature_header.strip()
    if provided.startswith("sha256="):
        provided = provided[7:]

    secrets_to_try = [current_secret]
    if previous_secret:
        secrets_to_try.append(previous_secret)

    for secret in secrets_to_try:
        if not secret:
            continue
        expected = compute_webhook_signature(raw_body, str(ts), secret)
        if hmac.compare_digest(provided, expected):
            return

    raise WebhookVerificationError("Invalid webhook HMAC signature")
