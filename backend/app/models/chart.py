from __future__ import annotations

from typing import Any

from .common import ApiModel


class Candle(ApiModel):
    time: str
    open: float
    high: float
    low: float
    close: float
    volume: float


class ChartPoint(ApiModel):
    time: str
    value: float


class Chart(ApiModel):
    symbol: str
    name: str
    source: str
    timeframe: str
    trail_bars: int
    candles: list[Candle]
    high52: list[ChartPoint]
    trail: list[ChartPoint]
    trades: list[dict[str, Any]]
    signal: dict[str, Any] | None = None
