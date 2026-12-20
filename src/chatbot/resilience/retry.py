from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable
from typing import TypeVar

from chatbot.resilience.deadline import Deadline

T = TypeVar("T")


async def retry_with_deadline(
    operation: Callable[[float], Awaitable[T]],
    deadline: Deadline,
    first_timeout_ms: int = 450,
    retry_timeout_ms: int = 500,
    backoff_ms: int = 50,
    jitter_ms: int = 25,
    retry_on: tuple[type[BaseException], ...] = (TimeoutError, OSError),
) -> T:
    if deadline.expired():
        raise TimeoutError("Request deadline expired before first attempt")

    first_timeout = deadline.capped_timeout_seconds(first_timeout_ms)
    try:
        return await asyncio.wait_for(operation(first_timeout), timeout=first_timeout)
    except retry_on:
        sleep_ms = max(0.0, float(backoff_ms) + random.uniform(0.0, float(max(0, jitter_ms))))
        sleep_seconds = sleep_ms / 1000.0
        if deadline.remaining_seconds() <= sleep_seconds:
            raise TimeoutError("Insufficient deadline budget remaining for retry") from None
        await asyncio.sleep(sleep_seconds)

    retry_timeout = deadline.capped_timeout_seconds(retry_timeout_ms)
    if retry_timeout <= 0.0:
        raise TimeoutError("Request deadline expired before retry attempt")
    return await asyncio.wait_for(operation(retry_timeout), timeout=retry_timeout)
