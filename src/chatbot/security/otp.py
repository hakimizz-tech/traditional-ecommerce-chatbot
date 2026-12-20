from __future__ import annotations

import hashlib
import hmac


def hash_otp(code: str, secret: str, order_id: str) -> str:
    message = f"{order_id}:{code.strip()}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def verify_otp_hash(code: str, secret: str, order_id: str, expected_digest: str) -> bool:
    actual = hash_otp(code=code, secret=secret, order_id=order_id)
    return hmac.compare_digest(actual, expected_digest)
