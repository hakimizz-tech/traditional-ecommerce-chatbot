from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class CartAddResult:
    added: bool
    deep_link: str | None = None


class CartPort(Protocol):
    async def add_item(
        self,
        user_id: str | None,
        sku: str,
        variant: str | None = None,
        quantity: int = 1,
    ) -> CartAddResult: ...
