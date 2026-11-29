"""
Chronological portfolio backtest — one shared pot of cash, walked day by day.

Mirrors how the system is traded by hand with GTT orders:
  every trading day:
    1. open:     a gap through the stop / target fills at the open
    2. open:     (daily timeframe only) yesterday's signals are bought
    3. intraday: stop-loss / target touched by the day's Low / High (GTT triggers)
  on each strategy bar's close (Friday ~3 PM for weekly):
    4. trailing stops move up to the lowest Low of the last TRAIL_BARS bars
    5. new 52-week-high stocks are bought (weekly: at Friday's close) if cash & slots allow

TARGET_ACTION=exit  -> sell at the target ("TGT Hit")         (default, like a GTT OCO)
TARGET_ACTION=hold  -> keep holding past the target; only the trailing stop exits
Costs (COST_PER_SIDE_PCT) are charged on every buy and sell.
"""
from __future__ import annotations

import math
from collections import defaultdict

import numpy as np
import pandas as pd

from .settings import Settings
from .strategy import position_size


def run_backtest(daily: pd.DataFrame, tf: pd.DataFrame, s: Settings,
                 live_prices: dict[str, float] | None = None) -> dict:
    """
    daily : daily OHLC (exits are checked on these, like GTT orders that trigger any day)
    tf    : strategy-timeframe bars with indicators (weekly by default) — decisions happen
            on each bar's last trading day: new buys, and moving trailing stops up.
    """
    start, end = pd.Timestamp(s.backtest_start), pd.Timestamp(s.end_date)
    bt = daily[(daily["Date"] >= start) & (daily["Date"] <= end)]
    if bt.empty:
        raise ValueError("No price data inside the backtest window")
    weekly = s.timeframe == "weekly"

    bars: dict[pd.Timestamp, dict[str, tuple]] = defaultdict(dict)
    for r in bt.itertuples(index=False):
        bars[r.Date][r.Symbol] = (r.Open, r.High, r.Low, r.Close)
    decide: dict[pd.Timestamp, dict[str, tuple]] = defaultdict(dict)
    for r in tf[(tf["Date"] >= start) & (tf["Date"] <= end)].itertuples(index=False):
        strength = (r.Close / r.Prior52WHigh - 1) if r.Prior52WHigh == r.Prior52WHigh else 0.0
        decide[r.Date][r.Symbol] = (int(r.Signal), strength, r.TrailLow)
    dates = sorted(bars)

    def bar_no(d: pd.Timestamp, i: int) -> int:  # bars held counts strategy-timeframe bars
        return d.to_period("W-FRI").ordinal if weekly else i

    c = s.cost_per_side_pct / 100
    hold_after_target = s.target_action == "hold"
    cash = float(s.capital)
    positions: dict[str, dict] = {}
    pending: dict[str, tuple] = {}  # daily mode: buy at next open
    last_close: dict[str, float] = {}
    trades, curve = [], []
    signals_total = skipped_slots = skipped_cash = 0
    now_bar = 0

    def close_position(sym: str, price: float, when: pd.Timestamp, reason: str):
        nonlocal cash
        p = positions.pop(sym)
        proceeds = p["qty"] * price * (1 - c)
        cash += proceeds
        trades.append(_trade_row(sym, p, when, price, proceeds - p["cost"], reason, now_bar - p["entry_bar"]))

    def stop_reason(p) -> str:
        return "TSL Hit" if p["tsl"] is not None and p["tsl"] >= p["initial_sl"] and p["stop"] == p["tsl"] else "SL Hit"

    def open_position(sym, price, d, trail_low, equity):
        nonlocal cash, skipped_slots, skipped_cash
        if len(positions) >= s.max_open_positions:
            skipped_slots += 1
            return
        qty = min(position_size(price, equity, s)["qty"], math.floor(cash / (price * (1 + c))))
        if qty <= 0:
            skipped_cash += 1
            return
        cost = qty * price * (1 + c)
        cash -= cost
        sl = price * (1 - s.stop_loss_pct / 100)
        tsl = trail_low if s.trail_bars > 0 and trail_low == trail_low and trail_low < price else None
        positions[sym] = {
            "entry_date": d, "entry_bar": now_bar, "entry_price": price, "qty": qty, "cost": cost,
            "initial_sl": sl, "tsl": tsl, "stop": max(sl, tsl or 0),
            "target": price * (1 + s.target_pct / 100), "target_hit": False,
        }

    def equity_now():
        return cash + sum(p["qty"] * last_close.get(x, p["entry_price"]) for x, p in positions.items())

    for i, d in enumerate(dates):
        now_bar = bar_no(d, i)
        day = bars[d]

        # 1. open: gap through the stop / target -> filled at the open
        for sym in list(positions):
            if sym not in day:
                continue
            o, p = day[sym][0], positions[sym]
            if o <= p["stop"]:
                close_position(sym, o, d, stop_reason(p) + " (gap)")
            elif o >= p["target"] and not p["target_hit"]:
                if hold_after_target:
                    p["target_hit"] = True
                else:
                    close_position(sym, o, d, "TGT Hit (gap)")

        # 2. daily mode: yesterday's signals bought at today's open
        if pending:
            eq = equity_now()
            for sym in sorted((x for x in pending if x in day), key=lambda x: -pending[x][0]):
                _, trail_low = pending.pop(sym)
                if sym not in positions:
                    open_position(sym, day[sym][0], d, trail_low, eq)

        # 3. during the day: stop / target touched (GTT triggers)
        for sym in list(positions):
            if sym not in day:
                continue
            _, h, l, cl = day[sym]
            p = positions[sym]
            hit_sl, hit_tg = l <= p["stop"], (h >= p["target"]) and not p["target_hit"]
            if hit_sl and (not hit_tg or s.same_bar_rule == "stop_first"):
                close_position(sym, p["stop"], d, stop_reason(p))
            elif hit_tg:
                if hold_after_target:
                    p["target_hit"] = True
                else:
                    close_position(sym, p["target"], d, "TGT Hit")
            elif s.time_stop_days and (d - p["entry_date"]).days >= s.time_stop_days:
                close_position(sym, cl, d, "Time Stop")

        for sym, (_, _, _, cl) in day.items():
            last_close[sym] = cl

        # 4. decision time (Friday close for weekly): move trailing stops up, then buy new 52W highs
        dec = decide.get(d)
        if dec:
            for sym, p in positions.items():
                if sym in dec and s.trail_bars > 0:
                    tl = dec[sym][2]
                    if tl == tl:
                        p["tsl"] = max(p["tsl"] or 0, tl)
                        p["stop"] = max(p["stop"], p["tsl"])
            fresh = [(sym, v) for sym, v in dec.items() if v[0] == 1 and sym in day]
            signals_total += len(fresh)
            eq = equity_now()
            for sym, (_, strength, trail_low) in sorted(fresh, key=lambda kv: -kv[1][1]):
                if sym in positions:
                    continue
                if weekly:
                    open_position(sym, day[sym][3], d, trail_low, eq)   # buy Friday ~3 PM ≈ close
                else:
                    pending[sym] = (strength, trail_low)

        invested = sum(p["qty"] * last_close[sym] for sym, p in positions.items())
        curve.append({"date": d, "equity": cash + invested, "cash": cash,
                      "invested_pct": invested / (cash + invested) * 100, "open_positions": len(positions)})

    # current market price: live Upstox LTP if we have it, else last close
    cmp = {**last_close, **{k: v for k, v in (live_prices or {}).items() if k in last_close}}
    last_day = dates[-1]
    open_pos = []
    for sym, p in positions.items():
        px = cmp[sym]
        value = p["qty"] * px * (1 - c)
        row = _trade_row(sym, p, last_day, px, value - p["cost"], "TGT Hit" if p["target_hit"] else "Open",
                         now_bar - p["entry_bar"])
        row.update(exit_date=None, status="open", unrealized_pnl=row["pnl"], unrealized_pct=row["pnl_pct"])
        open_pos.append(row)

    trades_df = pd.DataFrame(trades)
    open_df = pd.DataFrame(open_pos)
    curve_df = pd.DataFrame(curve)
    if live_prices and positions:  # reflect live prices in today's equity point
        curve_df.loc[curve_df.index[-1], "equity"] = cash + sum(p["qty"] * cmp[x] for x, p in positions.items())
    bench = benchmark_curve(bt, s.capital)
    curve_df = curve_df.merge(bench, on="date", how="left")
    curve_df["benchmark"] = curve_df["benchmark"].ffill()
    curve_df["drawdown_pct"] = (curve_df["equity"] / curve_df["equity"].cummax() - 1) * 100
    curve_df["benchmark_drawdown_pct"] = (curve_df["benchmark"] / curve_df["benchmark"].cummax() - 1) * 100

    ledger = build_ledger(trades_df, open_df, cmp)
    summary = compute_metrics(trades_df, open_df, curve_df, s)
    summary.update({"signals_total": signals_total, "skipped_no_slot": skipped_slots, "skipped_no_cash": skipped_cash})
    return {
        "summary": summary,
        "portfolio": portfolio_summary(ledger, cash, s),
        "ledger": ledger,
        "trades": trades_df,
        "open_positions": open_df,
        "equity_curve": curve_df,
        "yearly": yearly_returns(curve_df),
        "exit_breakdown": exit_breakdown(ledger),
        "per_symbol": per_symbol(trades_df),
        "trust": trust_checks(summary, s),
        "report": statistics_report(ledger, curve_df, s),
        "monthly": monthly_returns(curve_df),
    }


def _trade_row(sym: str, p: dict, when: pd.Timestamp, price: float, pnl: float, reason: str, bars: int) -> dict:
    invested = p["qty"] * p["entry_price"]
    gross = p["qty"] * (price - p["entry_price"])
    return {
        "symbol": sym,
        "entry_date": p["entry_date"].date().isoformat(),
        "exit_date": when.date().isoformat(),
        "entry_price": round(p["entry_price"], 2),
        "exit_price": round(price, 2),
        "qty": p["qty"],
        "initial_sl": round(p["initial_sl"], 2),
        "tsl": round(p["tsl"], 2) if p["tsl"] is not None else None,
        "stop_loss": round(p["stop"], 2),
        "target": round(p["target"], 2),
        "invested": round(invested, 2),
        "charges": round(gross - pnl, 2),
        "pnl": round(pnl, 2),
        "pnl_pct": round(pnl / invested * 100, 2),
        "hold_days": (when - p["entry_date"]).days,
        "bars_held": bars,
        "exit_reason": reason,
        "status": "closed",
    }


def build_ledger(trades: pd.DataFrame, open_pos: pd.DataFrame, cmp: dict[str, float]) -> pd.DataFrame:
    """Closed + open trades in one table, oldest entry first — same layout as the tracking sheet."""
    cols = ["symbol", "entry_date", "exit_date", "entry_price", "hold_days", "bars_held", "cmp", "initial_sl", "tsl",
            "stop_loss", "target", "exit_price", "qty", "invested", "charges", "pnl", "pnl_pct", "exit_reason", "status"]
    frames = [f for f in (trades, open_pos) if not f.empty]
    if not frames:
        led = pd.DataFrame(columns=cols)
    else:
        led = pd.concat(frames, ignore_index=True)
        led["cmp"] = led["symbol"].map(lambda x: round(cmp.get(x, float("nan")), 2))
        led = led[cols].sort_values(["entry_date", "symbol"]).reset_index(drop=True)
    led.insert(0, "sr", range(1, len(led) + 1))
    return led.rename(columns={"hold_days": "days_held", "pnl_pct": "ret_pct", "exit_reason": "remarks"})


def portfolio_summary(ledger: pd.DataFrame, cash: float, s: Settings) -> dict:
    is_open = ledger["status"] == "open"
    op, cl = ledger[is_open], ledger[~is_open]
    realized = float(cl["pnl"].sum())
    unrealized = float(op["pnl"].sum())
    net = realized + unrealized
    deployed = float(ledger["invested"].sum())
    market_value = float((op["qty"] * op["cmp"]).sum())
    remarks = ledger["remarks"].astype(str).str.replace(" (gap)", "", regex=False)
    return {
        "starting_capital": s.capital,
        "invested_capital": round(float(op["invested"].sum()), 2),
        "current_cash": round(cash, 2),
        "market_value": round(market_value, 2),
        "portfolio_value": round(cash + market_value, 2),
        "net_pnl": round(net, 2),
        "realized_pnl": round(realized, 2),
        "unrealized_pnl": round(unrealized, 2),
        "capital_per_stock": s.capital_per_stock if s.sizing_mode == "fixed_amount" else None,
        "sizing": (f"₹{s.capital_per_stock:,.0f} per stock" if s.sizing_mode == "fixed_amount"
                   else f"{s.risk_per_trade_pct}% risk per trade"),
        "net_return_pct": round(net / deployed * 100, 2) if deployed else 0.0,  # on money deployed
        "return_on_capital_pct": round(net / s.capital * 100, 2),
        "total_trades": len(ledger),
        "open_trades": int(is_open.sum()),
        "closed_trades": len(cl),
        "tgt_hit": int((remarks == "TGT Hit").sum()),
        "tsl_hit": int((remarks == "TSL Hit").sum()),
        "sl_hit": int((remarks == "SL Hit").sum()),
    }


# ─────────────────────────────────────────────────────────────── analytics
def benchmark_curve(bt: pd.DataFrame, capital: float) -> pd.DataFrame:
    """Equal-weight buy & hold of the same universe from the first day (no costs)."""
    px = bt.pivot(index="Date", columns="Symbol", values="Close").sort_index().ffill()
    px = px.loc[:, px.iloc[0] > 0]  # only stocks with a valid price on day one
    if px.empty:
        return pd.DataFrame({"date": [], "benchmark": []})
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


def exit_breakdown(ledger: pd.DataFrame) -> pd.DataFrame:
    if ledger.empty:
        return pd.DataFrame()
    g = ledger.groupby("remarks")
    return pd.DataFrame({
        "count": g["pnl"].count(), "total_pnl": g["pnl"].sum().round(2), "avg_pnl": g["pnl"].mean().round(2),
        "avg_ret_pct": g["ret_pct"].mean().round(2), "avg_days": g["days_held"].mean().round(1),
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


# ─────────────────────────────────────────────────────────────── report
def _streak(flags: pd.Series) -> int:
    best = run = 0
    for f in flags:
        run = run + 1 if f else 0
        best = max(best, run)
    return best


def statistics_report(ledger: pd.DataFrame, curve: pd.DataFrame, s: Settings) -> list[dict]:
    """
    AmiBroker-style "Statistics" report. Open trades are valued at CMP and counted, as AmiBroker
    does when a backtest ends with positions still open.
    Each row: {label, value, kind (money|pct|num|int|text), tone (pos|neg|"")}
    """
    def row(label, value, kind="money", tone=None):
        if tone is None:
            tone = "" if kind in ("int", "text") or not isinstance(value, (int, float)) or value == 0 else (
                "pos" if value > 0 else "neg")
        return {"label": label, "value": None if value is None or (isinstance(value, float) and not math.isfinite(value)) else value,
                "kind": kind, "tone": tone}

    eq = curve["equity"]
    days = (curve["date"].iloc[-1] - curve["date"].iloc[0]).days
    end_cap = float(eq.iloc[-1])
    net = end_cap - s.capital
    net_pct = net / s.capital * 100
    exposure = float(curve["invested_pct"].mean())
    cagr = _cagr(s.capital, end_cap, days)
    dd_pct = _max_dd(eq)
    dd_abs = float((eq - eq.cummax()).min())
    rets = eq.pct_change().dropna()
    sharpe = float(rets.mean() / rets.std() * np.sqrt(252)) if rets.std() > 0 else 0.0
    ulcer = float(np.sqrt((((eq / eq.cummax()) - 1) * 100).pow(2).mean()))
    costs = float(ledger["charges"].sum()) if len(ledger) else 0.0

    n = len(ledger)
    win = ledger[ledger["pnl"] > 0]
    loss = ledger[ledger["pnl"] <= 0]
    gross_win, gross_loss = float(win["pnl"].sum()), float(loss["pnl"].sum())
    avg_win = float(win["pnl"].mean()) if len(win) else 0.0
    avg_loss = float(loss["pnl"].mean()) if len(loss) else 0.0
    rar = cagr / exposure * 100 if exposure else 0.0

    def side(df, title, total_label, avg_label, largest_label, pick):
        if df.empty:
            return {"title": title, "headline": "0 (0.00 %)", "rows": []}
        big = df.loc[df["pnl"].idxmax() if pick == "max" else df["pnl"].idxmin()]
        flags = ledger.sort_values("exit_date", na_position="last")["pnl"].gt(0)
        return {
            "title": title,
            "headline": f"{len(df)} ({len(df) / n * 100:.2f} %)",
            "rows": [
                row(total_label, float(df["pnl"].sum())),
                row(avg_label, float(df["pnl"].mean())),
                row(f"{avg_label} %", float(df["ret_pct"].mean()), "pct"),
                row("Avg. Bars Held", float(df["bars_held"].mean()), "num", ""),
                row("Max. Consecutive", _streak(flags if pick == "max" else ~flags), "int"),
                row(largest_label, float(big["pnl"])),
                row(f"# bars in {largest_label.lower()}", int(big["bars_held"]), "int"),
            ],
        }

    return [
        {"title": "Statistics", "headline": "All trades", "rows": [
            row("Initial capital", s.capital, tone=""),
            row("Ending capital", end_cap, tone=""),
            row("Net Profit", net),
            row("Net Profit %", net_pct, "pct"),
            row("Exposure %", exposure, "pct", ""),
            row("Net Risk Adjusted Return %", net_pct / exposure * 100 if exposure else 0.0, "pct"),
            row("Annual Return %", cagr, "pct"),
            row("Risk Adjusted Return %", rar, "pct"),
            row("Total transaction costs", costs, tone=""),
        ]},
        {"title": "All trades", "headline": str(n), "rows": [
            row("Avg. Profit/Loss", float(ledger["pnl"].mean()) if n else 0.0),
            row("Avg. Profit/Loss %", float(ledger["ret_pct"].mean()) if n else 0.0, "pct"),
            row("Avg. Bars Held", float(ledger["bars_held"].mean()) if n else 0.0, "num", ""),
        ]},
        side(win, "Winners", "Total Profit", "Avg. Profit", "Largest win", "max"),
        side(loss, "Losers", "Total Loss", "Avg. Loss", "Largest loss", "min"),
        {"title": "Drawdown & ratios", "headline": "", "rows": [
            row("Max. system drawdown", dd_abs),
            row("Max. system % drawdown", dd_pct, "pct"),
            row("Recovery Factor", net / abs(dd_abs) if dd_abs else None, "num"),
            row("CAR/MaxDD", cagr / abs(dd_pct) if dd_pct else None, "num"),
            row("RAR/MaxDD", rar / abs(dd_pct) if dd_pct else None, "num"),
            row("Profit Factor", gross_win / abs(gross_loss) if gross_loss else None, "num"),
            row("Payoff Ratio", avg_win / abs(avg_loss) if avg_loss else None, "num"),
            row("Sharpe Ratio of trades", sharpe, "num"),
            row("Ulcer Index", ulcer, "num", ""),
            row("Ulcer Performance Index", (cagr - 0) / ulcer if ulcer else None, "num"),
        ]},
    ]


def monthly_returns(curve: pd.DataFrame) -> pd.DataFrame:
    """Month-by-month % return of the strategy (rows = years, columns = Jan..Dec, Year)."""
    eq = curve.set_index("date")["equity"]
    month_end = eq.resample("ME").last()
    prev = month_end.shift(1)
    prev.iloc[0] = eq.iloc[0]
    m = (month_end / prev - 1) * 100
    out = pd.DataFrame({"year": m.index.year, "month": m.index.month, "ret": m.values})
    table = out.pivot(index="year", columns="month", values="ret").round(2)
    names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    table.columns = [names[c - 1] for c in table.columns]
    year_end = eq.resample("YE").last()
    yprev = year_end.shift(1)
    yprev.iloc[0] = eq.iloc[0]
    table["Year"] = ((year_end / yprev - 1) * 100).round(2).values
    return table.reset_index()
