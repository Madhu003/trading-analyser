"""
Chronological portfolio backtest — one shared pot of cash, walked day by day.

Why not per-stock loops? Looping stock-by-stock compounds capital out of time
order, ignores that you can't fund every signal at once, and produces a
meaningless drawdown. Here every stock is processed on the same calendar:

  each trading day:
    1. open:   positions that gap through stop/target exit at the open price
    2. open:   yesterday's signals are bought at today's open (if cash & slots)
    3. intraday: stop-loss / target checked against the day's Low / High
    4. close:  mark-to-market equity, record new signals for tomorrow

Costs (COST_PER_SIDE_PCT) are charged on every buy and sell.
"""
from __future__ import annotations

import math
from collections import defaultdict

import numpy as np
import pandas as pd

from .settings import Settings
from .strategy import position_size


def run_backtest(df: pd.DataFrame, s: Settings) -> dict:
    start, end = pd.Timestamp(s.backtest_start), pd.Timestamp(s.end_date)
    bt = df[(df["Date"] >= start) & (df["Date"] <= end)]
    if bt.empty:
        raise ValueError("No price data inside the backtest window")

    bars: dict[pd.Timestamp, dict[str, tuple]] = defaultdict(dict)
    for r in bt.itertuples(index=False):
        strength = (r.Close / r.Prior52WHigh - 1) if r.Prior52WHigh == r.Prior52WHigh else 0.0
        bars[r.Date][r.Symbol] = (r.Open, r.High, r.Low, r.Close, r.Signal, strength)
    dates = sorted(bars)

    c = s.cost_per_side_pct / 100
    cash = float(s.capital)
    positions: dict[str, dict] = {}
    pending: dict[str, float] = {}
    last_close: dict[str, float] = {}
    trades, curve = [], []
    signals_total = skipped_slots = skipped_cash = 0

    def close_position(sym: str, price: float, when: pd.Timestamp, reason: str):
        nonlocal cash
        p = positions.pop(sym)
        proceeds = p["qty"] * price * (1 - c)
        cash += proceeds
        pnl = proceeds - p["cost"]
        trades.append({
            "symbol": sym,
            "entry_date": p["entry_date"].date().isoformat(),
            "exit_date": when.date().isoformat(),
            "entry_price": round(p["entry_price"], 2),
            "exit_price": round(price, 2),
            "qty": p["qty"],
            "stop_loss": round(p["stop"], 2),
            "target": round(p["target"], 2),
            "invested": round(p["cost"], 2),
            "pnl": round(pnl, 2),
            "pnl_pct": round(pnl / p["cost"] * 100, 2),
            "hold_days": (when - p["entry_date"]).days,
            "exit_reason": reason,
        })

    for d in dates:
        day = bars[d]
        equity_prev = cash + sum(p["qty"] * last_close.get(sym, p["entry_price"]) for sym, p in positions.items())

        # 1. gap exits at the open
        for sym in list(positions):
            if sym not in day:
                continue
            o, p = day[sym][0], positions[sym]
            if o <= p["stop"]:
                close_position(sym, o, d, "Stop Loss (gap)")
            elif o >= p["target"]:
                close_position(sym, o, d, "Target (gap)")

        # 2. entries at the open, strongest breakouts first
        todays = sorted((sym for sym in pending if sym in day), key=lambda x: -pending[x])
        for sym in todays:
            pending.pop(sym)
            if sym in positions:
                continue
            if len(positions) >= s.max_open_positions:
                skipped_slots += 1
                continue
            o = day[sym][0]
            qty = position_size(o, equity_prev, s)["qty"]
            qty = min(qty, math.floor(cash / (o * (1 + c))))
            if qty <= 0:
                skipped_cash += 1
                continue
            cost = qty * o * (1 + c)
            cash -= cost
            positions[sym] = {
                "entry_date": d, "entry_price": o, "qty": qty, "cost": cost,
                "stop": o * (1 - s.stop_loss_pct / 100), "target": o * (1 + s.target_pct / 100),
            }

        # 3. intraday stop / target, then optional time stop at the close
        for sym in list(positions):
            if sym not in day:
                continue
            _, h, l, cl, _, _ = day[sym]
            p = positions[sym]
            hit_sl, hit_tg = l <= p["stop"], h >= p["target"]
            if hit_sl and hit_tg:
                if s.same_bar_rule == "target_first":
                    close_position(sym, p["target"], d, "Target")
                else:
                    close_position(sym, p["stop"], d, "Stop Loss")
            elif hit_sl:
                close_position(sym, p["stop"], d, "Stop Loss")
            elif hit_tg:
                close_position(sym, p["target"], d, "Target")
            elif s.time_stop_days and (d - p["entry_date"]).days >= s.time_stop_days:
                close_position(sym, cl, d, "Time Stop")

        # 4. close: mark to market, queue tomorrow's entries
        for sym, (_, _, _, cl, sig, strength) in day.items():
            last_close[sym] = cl
            if sig == 1:
                signals_total += 1
                if sym not in positions:
                    pending[sym] = strength
        invested = sum(p["qty"] * last_close[sym] for sym, p in positions.items())
        curve.append({"date": d, "equity": cash + invested, "cash": cash,
                      "invested_pct": invested / (cash + invested) * 100, "open_positions": len(positions)})

    last_day = dates[-1]
    open_pos = []
    for sym, p in positions.items():
        px = last_close[sym]
        value = p["qty"] * px * (1 - c)
        open_pos.append({
            "symbol": sym,
            "entry_date": p["entry_date"].date().isoformat(),
            "entry_price": round(p["entry_price"], 2),
            "last_price": round(px, 2),
            "qty": p["qty"],
            "stop_loss": round(p["stop"], 2),
            "target": round(p["target"], 2),
            "invested": round(p["cost"], 2),
            "unrealized_pnl": round(value - p["cost"], 2),
            "unrealized_pct": round((value / p["cost"] - 1) * 100, 2),
            "hold_days": (last_day - p["entry_date"]).days,
        })

    trades_df = pd.DataFrame(trades)
    open_df = pd.DataFrame(open_pos)
    curve_df = pd.DataFrame(curve)
    bench = benchmark_curve(bt, s.capital)
    curve_df = curve_df.merge(bench, on="date", how="left")
    curve_df["benchmark"] = curve_df["benchmark"].ffill()

    summary = compute_metrics(trades_df, open_df, curve_df, s)
    summary.update({"signals_total": signals_total, "skipped_no_slot": skipped_slots, "skipped_no_cash": skipped_cash})
    return {
        "summary": summary,
        "trades": trades_df,
        "open_positions": open_df,
        "equity_curve": curve_df,
        "yearly": yearly_returns(curve_df),
        "exit_breakdown": exit_breakdown(trades_df),
        "per_symbol": per_symbol(trades_df),
        "trust": trust_checks(summary, s),
    }


# ─────────────────────────────────────────────────────────────── analytics
def benchmark_curve(bt: pd.DataFrame, capital: float) -> pd.DataFrame:
    """Equal-weight buy & hold of the same universe from the first day (no costs)."""
    px = bt.pivot(index="Date", columns="Symbol", values="Close").sort_index().ffill()
    px = px.loc[:, px.iloc[0].notna()]
    norm = px / px.iloc[0]
    return pd.DataFrame({"date": norm.index, "benchmark": (norm.mean(axis=1) * capital).values})


def _max_dd(series: pd.Series) -> float:
    return float(((series / series.cummax()) - 1).min() * 100) if len(series) else 0.0


def _cagr(first: float, last: float, days: int) -> float:
    years = max(days / 365.25, 1e-9)
    return ((last / first) ** (1 / years) - 1) * 100 if first > 0 and last > 0 else 0.0


def compute_metrics(trades: pd.DataFrame, open_pos: pd.DataFrame, curve: pd.DataFrame, s: Settings) -> dict:
    eq = curve["equity"]
    days = (curve["date"].iloc[-1] - curve["date"].iloc[0]).days
    rets = eq.pct_change().dropna()
    sharpe = float(rets.mean() / rets.std() * np.sqrt(252)) if rets.std() > 0 else 0.0
    n = len(trades)
    wins = trades[trades["pnl"] > 0] if n else trades
    losses = trades[trades["pnl"] <= 0] if n else trades
    gross_win = float(wins["pnl"].sum()) if n else 0.0
    gross_loss = float(-losses["pnl"].sum()) if n else 0.0
    unrealized = float(open_pos["unrealized_pnl"].sum()) if len(open_pos) else 0.0
    bench = curve["benchmark"].dropna()

    return {
        "start": curve["date"].iloc[0].date().isoformat(),
        "end": curve["date"].iloc[-1].date().isoformat(),
        "years": round(days / 365.25, 2),
        "initial_capital": s.capital,
        "final_equity": round(float(eq.iloc[-1]), 2),
        "total_return_pct": round((eq.iloc[-1] / s.capital - 1) * 100, 2),
        "cagr_pct": round(_cagr(s.capital, eq.iloc[-1], days), 2),
        "max_drawdown_pct": round(_max_dd(eq), 2),
        "sharpe": round(sharpe, 2),
        "benchmark_return_pct": round((bench.iloc[-1] / s.capital - 1) * 100, 2) if len(bench) else None,
        "benchmark_cagr_pct": round(_cagr(s.capital, bench.iloc[-1], days), 2) if len(bench) else None,
        "benchmark_max_drawdown_pct": round(_max_dd(bench), 2) if len(bench) else None,
        "closed_trades": n,
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": round(len(wins) / n * 100, 2) if n else 0.0,
        "breakeven_win_rate_pct": round(s.stop_loss_pct / (s.stop_loss_pct + s.target_pct) * 100, 2),
        "avg_win": round(float(wins["pnl"].mean()), 2) if len(wins) else 0.0,
        "avg_loss": round(float(losses["pnl"].mean()), 2) if len(losses) else 0.0,
        "profit_factor": round(gross_win / gross_loss, 2) if gross_loss > 0 else None,
        "expectancy_per_trade": round(float(trades["pnl"].mean()), 2) if n else 0.0,
        "realized_pnl": round(gross_win - gross_loss, 2),
        "unrealized_pnl": round(unrealized, 2),
        "open_positions": len(open_pos),
        "avg_hold_days": round(float(trades["hold_days"].mean()), 1) if n else 0.0,
        "avg_invested_pct": round(float(curve["invested_pct"].mean()), 1),
    }


def yearly_returns(curve: pd.DataFrame) -> pd.DataFrame:
    c = curve.set_index("date")
    rows, prev_eq, prev_b = [], None, None
    for year, g in c.groupby(c.index.year):
        start_eq = prev_eq if prev_eq is not None else g["equity"].iloc[0]
        start_b = prev_b if prev_b is not None else g["benchmark"].iloc[0]
        rows.append({
            "year": int(year),
            "strategy_pct": round((g["equity"].iloc[-1] / start_eq - 1) * 100, 2),
            "benchmark_pct": round((g["benchmark"].iloc[-1] / start_b - 1) * 100, 2),
            "max_drawdown_pct": round(_max_dd(g["equity"]), 2),
        })
        prev_eq, prev_b = g["equity"].iloc[-1], g["benchmark"].iloc[-1]
    return pd.DataFrame(rows)


def exit_breakdown(trades: pd.DataFrame) -> pd.DataFrame:
    if trades.empty:
        return pd.DataFrame()
    g = trades.groupby("exit_reason")["pnl"]
    return pd.DataFrame({
        "count": g.count(), "total_pnl": g.sum().round(2), "avg_pnl": g.mean().round(2),
        "avg_hold_days": trades.groupby("exit_reason")["hold_days"].mean().round(1),
    }).reset_index()


def per_symbol(trades: pd.DataFrame) -> pd.DataFrame:
    if trades.empty:
        return pd.DataFrame()
    g = trades.groupby("symbol")["pnl"]
    out = pd.DataFrame({
        "trades": g.count(), "total_pnl": g.sum().round(2),
        "win_rate_pct": (g.apply(lambda x: (x > 0).mean()) * 100).round(1),
        "best": g.max().round(2), "worst": g.min().round(2),
    }).reset_index()
    return out.sort_values("total_pnl", ascending=False).reset_index(drop=True)


def trust_checks(m: dict, s: Settings) -> dict:
    """Plain-language checks on whether the backtest result deserves belief."""
    checks = []

    def add(name, status, detail):
        checks.append({"check": name, "status": status, "detail": detail})

    n = m["closed_trades"]
    add("Sample size", "pass" if n >= 30 else "warn" if n >= 10 else "fail",
        f"{n} closed trades. Under 30 and the win rate is mostly luck.")

    pf = m["profit_factor"]
    if pf is None:
        add("Profit factor", "warn" if n == 0 else "pass", "No losing trades yet — not enough evidence.")
    else:
        add("Profit factor", "pass" if pf >= 1.5 else "warn" if pf >= 1.0 else "fail",
            f"{pf}: rupees won per rupee lost. Above 1.5 is solid, below 1 loses money.")

    edge = m["win_rate_pct"] - m["breakeven_win_rate_pct"]
    add("Win rate vs break-even", "pass" if edge >= 5 else "warn" if edge >= 0 else "fail",
        f"Won {m['win_rate_pct']}% vs {m['breakeven_win_rate_pct']}% needed to break even with "
        f"{s.stop_loss_pct:g}% stop / {s.target_pct:g}% target.")

    if m["benchmark_cagr_pct"] is not None:
        diff = m["cagr_pct"] - m["benchmark_cagr_pct"]
        add("Beats buy & hold", "pass" if diff >= 2 else "warn" if diff >= 0 else "fail",
            f"Strategy CAGR {m['cagr_pct']}% vs equal-weight buy & hold {m['benchmark_cagr_pct']}%.")

    dd = m["max_drawdown_pct"]
    add("Drawdown", "pass" if dd > -25 else "warn" if dd > -40 else "fail",
        f"Worst peak-to-trough fall {dd}%. Could you sit through that without quitting?")

    total = m["realized_pnl"] + m["unrealized_pnl"]
    share = m["unrealized_pnl"] / total if total > 0 else 0
    add("Result is realized", "pass" if share < 0.4 else "warn",
        f"{share * 100:.0f}% of the profit sits in {m['open_positions']} still-open trades that can still reverse.")

    if m["years"] < 5:
        add("Test length", "warn", f"Only {m['years']} years tested — include a bear market (2008, 2020, 2022).")
    else:
        add("Test length", "pass", f"{m['years']} years tested.")

    score = sum({"pass": 2, "warn": 1, "fail": 0}[c["status"]] for c in checks) / (2 * len(checks))
    failed = [c["check"] for c in checks if c["status"] == "fail"]
    if score >= 0.75 and not failed:
        verdict = "Credible — worth paper-trading"
    elif failed == ["Beats buy & hold"]:
        verdict = "The edge is real, but plain buy & hold did better"
    elif score >= 0.5:
        verdict = "Mixed — dig deeper before risking money"
    else:
        verdict = "Not trustworthy as configured"
    return {
        "score": round(score * 100),
        "verdict": verdict,
        "checks": checks,
        "caveats": [
            "Survivorship bias: the test uses today's NIFTY 100 list, so stocks that fell out of the index "
            "(the losers) are missing. Real results would likely be worse.",
            "Fills assume you buy at the next day's open and exit exactly at stop/target unless the price gaps past it.",
            "Past performance does not guarantee future results. Paper-trade before going live.",
        ],
    }
