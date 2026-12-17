"""
Event backtest for the four US systems. Long-only, no leverage, fractional shares, cash never negative.

Signals are computed on CLOSED bars; the order fills at the NEXT bar's open (daily: next day's open, intraday: next bar's open),
worse by `slippage_pct`, minus the broker fee max($1, 0.1% of value) per order on both sides. Data before `start` only warms the
indicators up. Positions still open at the end are closed at the last close (same slippage and fee). Not a profitability claim.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from . import strategies as S

FEE_MIN, FEE_RATE = 1.0, 0.001


def order_fee(value: float) -> float:
    return max(FEE_MIN, FEE_RATE * value) if value > 0 else 0.0


class Book:
    """Cash + positions + trade log. Every fill goes through here so fees, slippage and the no-negative-cash rule hold everywhere."""

    def __init__(self, cash: float, slippage_pct: float):
        self.cash, self.slip = float(cash), slippage_pct / 100
        self.pos: dict[str, dict] = {}
        self.trades: list[dict] = []
        self.fees = 0.0

    def buy_px(self, open_px: float) -> float:
        return open_px * (1 + self.slip)

    def affordable(self, px: float) -> float:
        """Max quantity with qty*px + fee <= cash."""
        return max(0.0, min((self.cash - FEE_MIN) / px, self.cash / (px * (1 + FEE_RATE))))

    def buy(self, sym, t, open_px, usd, min_usd=0.0, **meta) -> float | None:
        if not (open_px and open_px > 0) or usd <= 0:
            return None
        px = self.buy_px(open_px)
        qty = min(usd / px, self.affordable(px))
        if qty <= 0 or qty * px < min_usd:
            return None
        v = qty * px
        fee = order_fee(v)
        self.cash -= v + fee
        self.fees += fee
        p = self.pos.get(sym)
        if p:
            p["avg"] = (p["avg"] * p["qty"] + v) / (p["qty"] + qty)
            p["qty"] += qty
            p["fee"] += fee
        else:
            self.pos[sym] = {"qty": qty, "avg": px, "t0": t, "fee": fee, **meta}
        return px

    def sell(self, sym, t, open_px, reason, frac=1.0) -> bool:
        p = self.pos.get(sym)
        if not p or not (open_px and open_px > 0):
            return False
        q = p["qty"] if frac >= 0.999 else p["qty"] * frac
        px = open_px * (1 - self.slip)
        v = q * px
        fee = order_fee(v)
        efee = p["fee"] * q / p["qty"]
        pnl = (px - p["avg"]) * q - fee - efee
        self.cash += v - fee
        self.fees += fee
        days = (pd.Timestamp(t) - pd.Timestamp(p["t0"])).total_seconds() / 86400
        self.trades.append({"symbol": sym, "entry_time": pd.Timestamp(p["t0"]).isoformat(), "entry": round(p["avg"], 4),
                            "qty": round(q, 6), "exit_time": pd.Timestamp(t).isoformat(), "exit": round(px, 4), "reason": reason,
                            "pnl": round(pnl, 2), "pnl_pct": round(pnl / (p["avg"] * q) * 100, 2), "fees": round(fee + efee, 2),
                            "hold_days": round(days, 2)})
        p["qty"] -= q
        p["fee"] -= efee
        if p["qty"] < 1e-9:
            del self.pos[sym]
        return True

    def invested(self, closes: dict) -> float:
        return sum(p["qty"] * closes.get(s, p["avg"]) for s, p in self.pos.items())


class Curve:
    def __init__(self):
        self.t, self.eq, self.exp = [], [], []

    def add(self, t, equity, invested):
        self.t.append(pd.Timestamp(t))
        self.eq.append(float(equity))
        self.exp.append(invested / equity if equity > 0 else 0.0)

    def public(self) -> list[dict]:
        return [{"time": t.isoformat(), "equity": round(e, 2)} for t, e in zip(self.t, self.eq)]


def _dd(eq) -> float:
    eq = np.asarray(eq, float)
    return float((eq / np.maximum.accumulate(eq) - 1).min() * 100) if len(eq) else 0.0


def _cagr(first: float, last: float, t0, t1) -> float | None:
    days = (pd.Timestamp(t1) - pd.Timestamp(t0)).days
    if days < 30 or first <= 0 or last <= 0:
        return None
    return round(((last / first) ** (365.25 / days) - 1) * 100, 2)


def _metrics(book: Book, curve: Curve, start_cash: float, data: dict) -> dict:
    tr = book.trades
    pnl = np.array([t["pnl"] for t in tr])
    gl = -pnl[pnl <= 0].sum() if len(pnl) else 0.0
    last = curve.eq[-1] if curve.eq else start_cash
    m = {"return_pct": round((last / start_cash - 1) * 100, 2),
         "cagr_pct": _cagr(start_cash, last, curve.t[0], curve.t[-1]) if curve.t else None,
         "max_drawdown_pct": round(_dd([start_cash] + curve.eq), 2),
         "trades": len(tr),
         "win_rate_pct": round(float((pnl > 0).mean() * 100), 1) if len(pnl) else 0.0,
         "profit_factor": round(float(pnl[pnl > 0].sum() / gl), 2) if gl > 0 else None,
         "avg_hold_days": round(float(np.mean([t["hold_days"] for t in tr])), 2) if tr else 0.0,
         "fees_paid": round(book.fees, 2),
         "exposure_pct": round(float(np.mean(curve.exp)) * 100, 1) if curve.exp else 0.0,
         "final_equity": round(last, 2), "buy_hold": None}
    b = data.get("SPY")
    if b is not None and curve.t:
        d = S.prep(b)
        d = d[(d["Time"] >= curve.t[0].normalize()) & (d["Time"] <= curve.t[-1] + pd.Timedelta(days=1))]
        if len(d) > 1:
            c = d["Close"]
            m["buy_hold"] = {"symbol": "SPY", "return_pct": round((c.iloc[-1] / c.iloc[0] - 1) * 100, 2),
                             "cagr_pct": _cagr(c.iloc[0], c.iloc[-1], d["Time"].iloc[0], d["Time"].iloc[-1]),
                             "max_drawdown_pct": round(_dd(c), 2)}
    return m


def _result(book, curve, start_cash, data, cfg) -> dict:
    return {"trades": book.trades, "equity": curve.public(), "metrics": _metrics(book, curve, start_cash, data), "cfg": cfg.public()}


# ─────────────────────────────────────────────────────────────── daily systems
def _run_daily(system_id, data, cfg, start_cash, start, end, slip) -> dict:
    frames = {s: S.prep(df) for s, df in data.items() if df is not None and len(df)}
    dates = pd.DatetimeIndex(sorted(set().union(*[set(f["Time"]) for f in frames.values()]))) if frames else pd.DatetimeIndex([])
    O = {s: f.set_index("Time")["Open"].reindex(dates).to_numpy() for s, f in frames.items()}
    C = {s: f.set_index("Time")["Close"].reindex(dates).ffill().to_numpy() for s, f in frames.items()}
    has = {s: f.set_index("Time")["Close"].reindex(dates).notna().to_numpy() for s, f in frames.items()}
    lo = pd.Timestamp(start) if start is not None else None
    hi = pd.Timestamp(end) if end is not None else None

    rec: dict[str, list] = {}
    if system_id == "us_52w":
        for s, f in frames.items():
            rec[s] = S.features_52w(f, cfg).set_index("Time").reindex(dates).to_dict("records")
    elif system_id == "us_rsi2":
        for s in cfg.symbols:
            if s in frames:
                rec[s] = S.rsi2_features(frames[s], cfg).set_index("Time").reindex(dates).to_dict("records")

    book, curve = Book(start_cash, slip), Curve()
    pend_sell: dict[str, tuple] = {}     # symbol -> (reason, fraction)
    pend_buy: list[tuple] = []           # (symbol, usd, reason)
    entry_i: dict[str, int] = {}
    rebalanced = False
    last_i = None
    for i, t in enumerate(dates):
        if (lo is not None and t < lo) or (hi is not None and t > hi):
            continue
        last_i = i
        # 1. orders decided at the previous close fill at today's open: sells first, then buys
        for s, (why, frac) in list(pend_sell.items()):
            if s not in book.pos:
                pend_sell.pop(s)
            elif has[s][i] and book.sell(s, t, O[s][i], why, frac):
                pend_sell.pop(s)
                if s not in book.pos:
                    entry_i.pop(s, None)
        for s, usd, why in pend_buy:
            if not has[s][i] or (system_id == "us_52w" and (s in book.pos or len(book.pos) >= cfg.max_positions)):
                continue
            if book.buy(s, t, O[s][i], usd, cfg.min_order_usd) is not None:
                entry_i.setdefault(s, i)
        pend_buy = []
        closes = {s: float(v[i]) for s, v in C.items() if not np.isnan(v[i])}
        inv = book.invested(closes)
        equity = book.cash + inv
        curve.add(t, equity, inv)
        # 2. signals on today's close -> orders for the next open
        if system_id == "us_52w":
            rows = {s: r[i] for s, r in rec.items() if has[s][i]}
            held = {s: {"entry": p["avg"], "qty": p["qty"]} for s, p in book.pos.items()}
            out = S.decide_52w(rows, held, equity, cfg)
            pend_sell = {x["symbol"]: (x["reason"], 1.0) for x in out["sells"]}
            pend_buy = [(b["symbol"], b["usd"], b["reason"]) for b in out["buys"]]
        elif system_id == "us_rsi2":
            for s, r in rec.items():
                if not has[s][i]:
                    continue
                p = book.pos.get(s)
                d = S.decide_rsi2(r[i], {"entry": p["avg"], "held_days": i - entry_i.get(s, i) + 1} if p else None, cfg)
                if d["action"] == "SELL" and p:
                    pend_sell[s] = (d["reason"], 1.0)
                elif d["action"] == "BUY" and not p:
                    pend_buy.append((s, equity * cfg.position_pct / 100, d["reason"]))
        else:  # us_dual
            prev = dates[i - 1] if i > 0 else None
            if S.is_rebalance_day(t, prev, cfg) or not rebalanced:
                rebalanced = True
                tw = S.target_weights({s: f[f["Time"] <= t] for s, f in frames.items()}, t, cfg)
                hold = {s: p["qty"] * closes.get(s, p["avg"]) for s, p in book.pos.items()}
                pend_sell, pend_buy = {}, []
                for o in S.rebalance_orders(tw, hold, equity, cfg):
                    if o["side"] == "SELL":
                        pend_sell[o["symbol"]] = (o["reason"], o["usd"] / hold[o["symbol"]])
                    elif has[o["symbol"]][i]:
                        pend_buy.append((o["symbol"], o["usd"], o["reason"]))
    if last_i is not None:   # liquidate at the last close so every trade is on the books
        t = dates[last_i]
        for s in list(book.pos):
            book.sell(s, t, C[s][last_i], "Open at end")
        curve.eq[-1] = book.cash
        curve.exp[-1] = 0.0
    return _result(book, curve, start_cash, data, cfg)


# ─────────────────────────────────────────────────────────────── intraday ORB
def _run_orb(data, cfg, start_cash, start, end, slip) -> dict:
    book, curve = Book(start_cash, slip), Curve()
    bar = pd.Timedelta(minutes=cfg.bar_min)
    days: dict[str, dict] = {}       # symbol -> {day: DataFrame of that session}
    prevc: dict[str, dict] = {}      # symbol -> {day: previous session's last close}
    for s in cfg.symbols:
        if s not in data or not len(data[s]):
            continue
        d = S.prep(data[s])
        mod = d["Time"].dt.hour * 60 + d["Time"].dt.minute
        d = d[(mod >= cfg.open_min) & (mod < cfg.close_min)].reset_index(drop=True)
        g = {k: v.reset_index(drop=True) for k, v in d.groupby(d["Time"].dt.normalize())}
        days[s], keys = g, sorted(g)
        prevc[s] = {k: (float(g[keys[j - 1]]["Close"].iloc[-1]) if j else None) for j, k in enumerate(keys)}
    times = sorted({t for g in days.values() for df in g.values() for t in df["Time"]})
    if start is not None:
        times = [t for t in times if t.normalize() >= pd.Timestamp(start).normalize()]
    if end is not None:
        times = [t for t in times if t.normalize() <= pd.Timestamp(end).normalize()]
    idx = {s: {d: dict(zip(df["Time"], range(len(df)))) for d, df in g.items()} for s, g in days.items()}
    last_close: dict[str, float] = {}
    traded: set = set()
    pend_buy: dict[str, dict] = {}
    pend_sell: dict[str, str] = {}
    equity = start_cash
    for n, t in enumerate(times):
        day = t.normalize()
        at = {s: idx[s][day][t] for s in days if day in idx[s] and t in idx[s][day]}
        if n == 0 or day != times[n - 1].normalize():
            traded, pend_buy, pend_sell = set(), {}, {}
        # 1. fills at this bar's open
        for s, why in list(pend_sell.items()):
            if s in at and book.sell(s, t, float(days[s][day]["Open"].iloc[at[s]]), why):
                pend_sell.pop(s)
        for s, sig in list(pend_buy.items()):
            if s not in at or s in book.pos:
                continue
            o = float(days[s][day]["Open"].iloc[at[s]])
            px = book.buy_px(o)
            stop, target = S.orb_levels(sig["range_high"], sig["range_low"], px, cfg)
            pend_buy.pop(s)
            if px <= stop or len(book.pos) >= cfg.max_positions:
                continue
            usd = min(equity * cfg.risk_pct / 100 / (px - stop) * px, equity * cfg.position_pct / 100)
            book.buy(s, t, o, usd, cfg.min_order_usd, stop=stop, target=target)
        for s, k in at.items():
            last_close[s] = float(days[s][day]["Close"].iloc[k])
        inv = book.invested(last_close)
        equity = book.cash + inv
        # 2. session end: whatever is left is closed at this bar's close
        nxt = times[n + 1] if n + 1 < len(times) else None
        if nxt is None or nxt.normalize() != day:
            for s in list(book.pos):
                book.sell(s, t + bar, last_close[s], "End of session")
            equity, inv = book.cash, 0.0
        curve.add(t + bar, equity, inv)
        # 3. signals on this bar's close
        for s, k in at.items():
            if s in pend_buy or s in pend_sell or k == len(days[s][day]) - 1:
                continue
            p = book.pos.get(s)
            pos = {"entry": p["avg"], "stop": p["stop"], "target": p["target"]} if p else None
            sig = S.orb_signal(days[s][day].iloc[:k + 1], prevc[s][day], pos, cfg, t + bar, traded_today=s in traded)
            if sig["action"] == "BUY" and not p:
                pend_buy[s] = sig
                traded.add(s)
            elif sig["action"] == "SELL" and p:
                pend_sell[s] = sig["reason"]
    return _result(book, curve, start_cash, data, cfg)


def backtest(system_id: str, data: dict[str, pd.DataFrame], cfg=None, start_cash: float = 10_000.0, start=None, end=None,
             slippage_pct: float = 0.05) -> dict:
    """
    data: symbol -> DataFrame(Time, Open, High, Low, Close, Volume); `cfg`: None, a dict of overrides or a config object.
    Returns {trades, equity, metrics, cfg}. metrics: return_pct, cagr_pct (None under 30 days), max_drawdown_pct (negative),
    trades, win_rate_pct, profit_factor (None without losses), avg_hold_days, fees_paid, exposure_pct, final_equity, buy_hold (SPY).
    """
    c = S.make_config(system_id, cfg)
    if not (start_cash > 0) or not (0 <= slippage_pct < 5):
        raise ValueError("start_cash must be > 0 and slippage_pct in [0, 5)")
    if system_id == "us_orb":
        return _run_orb(data, c, float(start_cash), start, end, slippage_pct)
    return _run_daily(system_id, data, c, float(start_cash), start, end, slippage_pct)
