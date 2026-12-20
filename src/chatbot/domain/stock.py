from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class StockBand(StrEnum):
    IN_STOCK = "in_stock"
    LOW_STOCK = "low_stock"
    OUT_OF_STOCK = "out_of_stock"


@dataclass(frozen=True, slots=True)
class StockStatus:
    band: StockBand
    as_of: datetime


def band_from_available(available: int, low_stock_threshold: int = 5) -> StockBand:
    if available <= 0:
        return StockBand.OUT_OF_STOCK
    if available <= low_stock_threshold:
        return StockBand.LOW_STOCK
    return StockBand.IN_STOCK
