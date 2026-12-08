"""Screen + backtest runs."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from .common import ApiModel


class RunRequest(BaseModel):
    """Settings to override for this run (any key of config.yaml except secrets / order limits)."""

    overrides: dict[str, Any] = {}


class Signal(ApiModel):
    """A stock that hit a new 52-week high on the latest trading day, with its buy plan."""

    symbol: str
    name: str | None = None
    hit_date: str | None = None
    price: float | None = None
    prior_52w_high: float | None = None
    qty: int | None = None
    investment: float | None = None
    initial_sl: float | None = None
    tsl: float | None = None
    stop_loss: float | None = None
    target: float | None = None
    fresh_breakout: bool | None = None
    volume_ratio: float | None = None
    filters_ok: bool | None = None
    filter_note: str | None = None


class LedgerRow(ApiModel):
    """One backtest trade (closed or still open) in the tracking-sheet layout."""

    sr: int | None = None
    symbol: str
    entry_date: str | None = None
    exit_date: str | None = None
    entry_price: float | None = None
    exit_price: float | None = None
    qty: int | None = None
    pnl: float | None = None
    ret_pct: float | None = None
    remarks: str | None = None
    status: str | None = None


class Backtest(ApiModel):
    summary: dict[str, Any] | None = None
    portfolio: dict[str, Any] | None = None
    trust: dict[str, Any] | None = None
    report: list[dict[str, Any]] | None = None
    ledger: list[LedgerRow] = []
    equity_curve: list[dict[str, Any]] = []
    yearly: list[dict[str, Any]] = []
    monthly: list[dict[str, Any]] = []
    exit_breakdown: list[dict[str, Any]] = []
    per_symbol: list[dict[str, Any]] = []


class RunResult(ApiModel):
    run_id: int | None = None
    run_at: str
    data_source: str | None = None
    market_date: str | None = None
    live_prices: bool | None = None
    settings: dict[str, Any] | None = None
    signals: list[Signal] = []
    backtest: Backtest
    storage_error: str | None = None


class RunListItem(ApiModel):
    run_id: int
    run_at: str
    data_source: str | None = None
    market_date: str | None = None
    cagr_pct: float | None = None
    benchmark_cagr_pct: float | None = None
    max_drawdown_pct: float | None = None
    closed_trades: int | None = None
    trust_score: int | None = None
