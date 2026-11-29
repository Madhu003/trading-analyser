"""
52-week-high breakout rules and position sizing.

  Prior52WHigh = highest High of the previous LOOKBACK bars (today excluded)
  In zone      = Close >= Prior52WHigh * (1 - tolerance)
  Signal       = first day the stock enters the zone (no re-signal while it stays there)

Sizing (fixed-fractional risk):
  risk ₹       = equity * RISK_PER_TRADE_PCT
  risk/share   = price * STOP_LOSS_PCT
  qty          = floor(risk ₹ / risk/share), capped by MAX_POSITION_PCT of equity
"""
from __future__ import annotations

import math

import pandas as pd

from .settings import Settings


def add_indicators(df: pd.DataFrame, s: Settings) -> pd.DataFrame:
    df = df.sort_values(["Symbol", "Date"]).copy()
    g = df.groupby("Symbol", group_keys=False)
    df["Prior52WHigh"] = g["High"].transform(
        lambda x: x.shift(1).rolling(s.lookback_days, min_periods=s.lookback_days).max()
    )
    df["Low52W"] = g["Low"].transform(lambda x: x.rolling(s.lookback_days, min_periods=s.lookback_days).min())
    df["InZone"] = (df["Close"] >= df["Prior52WHigh"] * (1 - s.near_high_tolerance_pct / 100)).astype(int)
    prev = df.groupby("Symbol")["InZone"].shift(1).fillna(0).astype(int)
    df["Signal"] = ((df["InZone"] == 1) & (prev == 0)).astype(int)
    # consecutive days in zone (1 = fresh breakout today)
    run_id = (df["InZone"] != prev).cumsum()
    df["DaysInZone"] = df.groupby(["Symbol", run_id]).cumcount().add(1).where(df["InZone"] == 1, 0)
    return df


def position_size(price: float, equity: float, s: Settings) -> dict:
    stop = price * (1 - s.stop_loss_pct / 100)
    target = price * (1 + s.target_pct / 100)
    risk_per_share = price - stop
    risk_budget = equity * s.risk_per_trade_pct / 100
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
        "capped": qty * risk_per_share < risk_budget * 0.999 and qty > 0,
    }


def current_signals(df: pd.DataFrame, s: Settings, names: dict[str, tuple[str, str]],
                    live_prices: dict[str, float] | None = None) -> pd.DataFrame:
    """Stocks in the 52W-high zone on their latest bar, with buy plan."""
    latest = df.groupby("Symbol").tail(1)
    newest = latest["Date"].max()
    # skip symbols whose data is stale (e.g. suspended)
    latest = latest[latest["Date"] >= newest - pd.Timedelta(days=5)]
    rows = []
    for _, r in latest.iterrows():
        if pd.isna(r["Prior52WHigh"]):
            continue
        live = (live_prices or {}).get(r["Symbol"])
        price = live or r["Close"]
        dist = (price / r["Prior52WHigh"] - 1) * 100
        in_zone = dist >= -s.near_high_tolerance_pct
        if not in_zone:
            continue
        p = position_size(price, s.capital, s)
        name, industry = names.get(r["Symbol"], ("", ""))
        rows.append({
            "symbol": r["Symbol"],
            "name": name,
            "industry": industry,
            "as_of": r["Date"].date().isoformat(),
            "price": round(price, 2),
            "price_source": "upstox_ltp" if live else "last_close",
            "prior_52w_high": round(r["Prior52WHigh"], 2),
            "pct_vs_52w_high": round(dist, 2),
            "days_in_zone": int(r["DaysInZone"]) if r["InZone"] else 0,
            "fresh_breakout": bool(r["Signal"]) or (live is not None and r["InZone"] == 0),
            "qty": p["qty"],
            "investment": p["investment"],
            "stop_loss": p["stop"],
            "target": p["target"],
            "max_loss": p["max_loss"],
            "potential_gain": p["potential_gain"],
            "size_capped": p["capped"],
        })
    out = pd.DataFrame(rows)
    if not out.empty:
        out = out.sort_values(["fresh_breakout", "pct_vs_52w_high"], ascending=[False, False]).reset_index(drop=True)
    return out
