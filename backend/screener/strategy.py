"""
52-week-high breakout rules and position sizing — the LearnApp "Basics of Trading" system.

  Universe  : NSE / NIFTY 100
  Timeframe : weekly bars (Mon–Fri); scan every Friday ~3 PM          TIMEFRAME
  Buy       : this bar crosses the range of the previous 52 bars      LOOKBACK_BARS, SIGNAL_PRICE
              (High > highest High of the prior 52 weeks)
  Stop      : max(entry − 30%, lowest Low of the last 10 bars)        STOP_LOSS_PCT, TRAIL_BARS
              re-checked every Friday, only ever moved up
  Target    : entry + 60%  (sell, like a GTT OCO order)               TARGET_PCT, TARGET_ACTION
  Size      : ₹5,000 per stock, max 20 stocks                         CAPITAL_PER_STOCK, MAX_OPEN_POSITIONS

Sizing (SIZING_MODE):
  fixed_amount : qty = floor(CAPITAL_PER_STOCK / price)          e.g. 5000 / 528.65 = 9
  risk_pct     : qty = floor(equity * RISK% / (price * STOP_LOSS%)), capped at MAX_POSITION_PCT
"""
from __future__ import annotations

import math

import pandas as pd

from .settings import Settings


def to_timeframe(daily: pd.DataFrame, timeframe: str) -> pd.DataFrame:
    """Daily OHLCV -> weekly bars (Mon–Fri). Each bar is dated on its last trading day."""
    if timeframe == "daily":
        return daily.sort_values(["Symbol", "Date"]).copy()
    d = daily.sort_values(["Symbol", "Date"]).copy()
    d["_wk"] = d["Date"].dt.to_period("W-FRI")
    w = d.groupby(["Symbol", "_wk"], sort=True).agg(
        Date=("Date", "last"), Open=("Open", "first"), High=("High", "max"),
        Low=("Low", "min"), Close=("Close", "last"), Volume=("Volume", "sum"),
    ).reset_index().drop(columns="_wk")
    return w


def add_indicators(bars: pd.DataFrame, s: Settings) -> pd.DataFrame:
    """Signals on the strategy timeframe (weekly by default)."""
    df = bars.sort_values(["Symbol", "Date"]).copy()
    g = df.groupby("Symbol", group_keys=False)
    n = s.lookback_bars
    df["Prior52WHigh"] = g["High"].transform(lambda x: x.shift(1).rolling(n, min_periods=n).max())
    df["Low52W"] = g["Low"].transform(lambda x: x.rolling(n, min_periods=n).min())
    probe = df["High"] if s.signal_price == "high" else df["Close"]
    df["Signal"] = (probe >= df["Prior52WHigh"] * (1 - s.near_high_tolerance_pct / 100)).astype(int)
    df["InZone"] = df["Signal"]
    prev = df.groupby("Symbol")["Signal"].shift(1).fillna(0).astype(int)
    run_id = (df["Signal"] != prev).cumsum()
    df["DaysInZone"] = df.groupby(["Symbol", run_id]).cumcount().add(1).where(df["Signal"] == 1, 0)
    df["Fresh"] = ((df["Signal"] == 1) & (prev == 0)).astype(int)
    if s.trail_bars > 0:
        df["TrailLow"] = g["Low"].transform(lambda x: x.rolling(s.trail_bars, min_periods=1).min())
    else:
        df["TrailLow"] = float("nan")
    return df


def position_size(price: float, equity: float, s: Settings) -> dict:
    stop = price * (1 - s.stop_loss_pct / 100)
    target = price * (1 + s.target_pct / 100)
    risk_per_share = price - stop
    risk_budget = equity * s.risk_per_trade_pct / 100
    if s.sizing_mode == "fixed_amount":
        qty = math.floor(s.capital_per_stock / price)
    else:
        qty = math.floor(risk_budget / risk_per_share) if risk_per_share > 0 else 0
        qty = min(qty, math.floor(equity * s.max_position_pct / 100 / price))
    qty = max(qty, 0)
    return {
        "qty": qty,
        "stop": round(stop, 2),
        "target": round(target, 2),
        "investment": round(qty * price, 2),
        "max_loss": round(qty * (stop - price), 2),
        "potential_gain": round(qty * (target - price), 2),
        "capped": s.sizing_mode == "risk_pct" and qty > 0 and qty * risk_per_share < risk_budget * 0.999,
    }


def current_signals(bars: pd.DataFrame, s: Settings, names: dict[str, tuple[str, str]],
                    live_prices: dict[str, float] | None = None) -> pd.DataFrame:
    """
    Stocks making a new 52-week high on their latest (possibly still-forming) bar — the
    Friday-3PM scan — with quantity, initial SL, trailing SL, effective stop and target.
    """
    latest = bars.groupby("Symbol").tail(1)
    newest = latest["Date"].max()
    latest = latest[latest["Date"] >= newest - pd.Timedelta(days=5)]  # skip suspended / stale
    rows = []
    for _, r in latest.iterrows():
        if pd.isna(r["Prior52WHigh"]):
            continue
        live = (live_prices or {}).get(r["Symbol"])
        price = live or r["Close"]
        bar_high = max(r["High"], live or 0)
        probe = bar_high if s.signal_price == "high" else price
        if probe < r["Prior52WHigh"] * (1 - s.near_high_tolerance_pct / 100):
            continue
        p = position_size(price, s.capital, s)
        tsl = r["TrailLow"] if s.trail_bars > 0 and r["TrailLow"] == r["TrailLow"] else None
        stop = max(p["stop"], tsl or 0)
        name, industry = names.get(r["Symbol"], ("", ""))
        rows.append({
            "symbol": r["Symbol"],
            "name": name,
            "industry": industry,
            "as_of": r["Date"].date().isoformat(),
            "price": round(price, 2),
            "price_source": "upstox_ltp" if live else "last_close",
            "prior_52w_high": round(r["Prior52WHigh"], 2),
            "pct_vs_52w_high": round((price / r["Prior52WHigh"] - 1) * 100, 2),
            "days_in_zone": int(r["DaysInZone"]) if r["Signal"] else 1,
            "fresh_breakout": bool(r["Fresh"]) or not r["Signal"],
            "qty": p["qty"],
            "investment": p["investment"],
            "initial_sl": p["stop"],
            "tsl": round(tsl, 2) if tsl else None,
            "stop_loss": round(stop, 2),
            "target": p["target"],
            "max_loss": round(p["qty"] * (stop - price), 2),
            "potential_gain": p["potential_gain"],
            "size_capped": p["capped"],
        })
    out = pd.DataFrame(rows)
    if not out.empty:
        out["_affordable"] = out["qty"] > 0
        out = (out.sort_values(["_affordable", "fresh_breakout", "pct_vs_52w_high"], ascending=[False, False, False])
                  .drop(columns="_affordable").reset_index(drop=True))
    return out
