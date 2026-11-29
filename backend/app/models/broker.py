"""Read-only views of the Upstox account, the tool portfolio and the reconciliation."""
from __future__ import annotations

from .common import ApiModel


class BrokerOverview(ApiModel):
    user_name: str | None = None
    user_id: str | None = None
    broker: str | None = None
    available_margin: float | None = None
    used_margin: float | None = None
    market_status: str | None = None


class BrokerOrder(ApiModel):
    order_id: str | None = None
    time: str | None = None
    symbol: str
    side: str | None = None
    qty: int | None = None
    filled: int | None = None
    pending: int | None = None
    status: str | None = None
    bucket: str
    from_tool: bool


class GttLeg(ApiModel):
    strategy: str
    trigger_price: float | None = None
    status: str | None = None
    order_id: str | None = None


class GttOrder(ApiModel):
    gtt_order_id: str
    symbol: str
    qty: int | None = None
    state: str
    legs: list[GttLeg]


class Holding(ApiModel):
    symbol: str
    qty: int
    tool_qty: int
    other_qty: int
    avg_price: float | None = None
    last_price: float | None = None
    pnl: float | None = None
    from_tool: bool
    nifty100: bool


class Position(ApiModel):
    symbol: str
    product: str | None = None
    qty: int | None = None


class Trade(ApiModel):
    trade_id: str | None = None
    order_id: str | None = None
    symbol: str
    side: str | None = None
    qty: int | None = None
    price: float | None = None


class SyncResult(ApiModel):
    checked: int
    updated: int
    tool_position_changes: int


class TallyCheck(ApiModel):
    check: str
    ok: bool
    ms: int
    detail: str


class TallyFinding(ApiModel):
    level: str
    item: str
    detail: str


class Tally(ApiModel):
    ok: bool
    checked_at: str
    checks: list[TallyCheck]
    findings: list[TallyFinding]
    counts: dict[str, int]


class ToolPosition(ApiModel):
    id: int
    symbol: str
    qty: int
    status: str
    plan_price: float | None = None
    fill_price: float | None = None
    stop_loss: float | None = None
    target: float | None = None
    gtt_id: str | None = None
    pnl: float | None = None
    unrealized_pnl: float | None = None


class ToolPositions(ApiModel):
    positions: list[ToolPosition]
    changes: list[dict]
