from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

import valkey.asyncio as valkey_async
from valkey.exceptions import ValkeyError

_ALLOWED_SCHEMES = frozenset({"valkey", "valkeys", "redis", "rediss", "unix"})


def normalize_valkey_url(url: str) -> str:
    cleaned = url.strip()
    if not cleaned:
        raise ValueError("Valkey URL must not be empty")
    scheme = urlsplit(cleaned).scheme.lower()
    if scheme not in _ALLOWED_SCHEMES:
        raise ValueError(f"Unsupported Valkey URL scheme: '{scheme}'")
    if scheme in {"valkey", "valkeys"}:
        rest = cleaned[len(scheme) :]
        if not rest.startswith("://"):
            raise ValueError(f"Invalid Valkey URL format: missing '://' after '{scheme}'")
        target_scheme = "rediss" if scheme == "valkeys" else "redis"
        return f"{target_scheme}{rest}"
    return cleaned


def create_valkey_client(
    url: str,
    max_connections: int = 50,
    socket_timeout_seconds: float = 0.5,
    socket_connect_timeout_seconds: float = 0.5,
    health_check_interval: int = 30,
    decode_responses: bool = True,
) -> valkey_async.Valkey:
    normalized = normalize_valkey_url(url)
    return valkey_async.from_url(
        normalized,
        max_connections=max(1, max_connections),
        socket_timeout=max(0.05, socket_timeout_seconds),
        socket_connect_timeout=max(0.05, socket_connect_timeout_seconds),
        health_check_interval=max(0, health_check_interval),
        decode_responses=decode_responses,
    )


async def ping_valkey(client: Any) -> bool:
    try:
        return bool(await client.ping())
    except (ValkeyError, OSError, TimeoutError):
        return False


async def close_valkey_client(client: Any) -> None:
    await client.aclose()
