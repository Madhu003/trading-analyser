"""Real Upstox orders: preview (no side effects) -> confirm -> place."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from .common import ApiModel


class PreviewRequest(BaseModel):
    action: str                     # BUY | SELL
    symbol: str
    qty: int | None = None
    price: float | None = None
    stop_loss: float | None = None
    target: float | None = None
    # trailing stop-loss gap, % of the price (None = the stop's own distance, 0 = no trailing)
    trail_pct: float | None = None


class PlaceRequest(BaseModel):
    confirm_token: str


class OrderCheck(ApiModel):
    check: str
    ok: bool
    blocking: bool
    detail: str


class OrderPreview(ApiModel):
    mode: str
    action: str
    symbol: str
    plan: dict[str, Any]
    checks: list[OrderCheck]
    blocked_by: list[str]
    steps: list[str]
    confirm_token: str | None = None
    expires_in: int | None = None


class PlacedOrder(ApiModel):
    action: str
    symbol: str
    qty: int
    price: float | None = None
    status: str
    mode: str
    gtt_id: str | None = None
    order_id: str | None = None
    message: str | None = None
    tool_position_id: int | None = None


class OrderRow(ApiModel):
    id: int
    time: str
    mode: str | None = None
    action: str | None = None
    symbol: str | None = None
    qty: int | None = None
    price: float | None = None
    status: str | None = None
    broker_status: str | None = None


class OrderLimits(ApiModel):
    max_order_value: float
    max_orders_per_day: int
    price_tolerance_pct: float
    duplicate_window_min: int
    max_open_positions: int


class OrderLog(ApiModel):
    mode: str
    limits: OrderLimits
    orders: list[OrderRow]
