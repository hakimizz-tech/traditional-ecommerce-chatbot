from __future__ import annotations

from typing import Protocol


class SmsPort(Protocol):
    async def send(self, phone: str, text: str) -> bool: ...
