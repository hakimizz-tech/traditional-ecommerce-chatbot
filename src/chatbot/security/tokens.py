from __future__ import annotations

import hashlib
import hmac
import secrets

TOKEN_PREFIX = "tok_"


def generate_action_token(nbytes: int = 24) -> str:
    return f"{TOKEN_PREFIX}{secrets.token_urlsafe(nbytes)}"


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def verify_token_hash(token: str, expected_digest: str) -> bool:
    actual = hash_token(token)
    return hmac.compare_digest(actual, expected_digest)
