"""
US systems, LONG-ONLY (Upstox US allows no shorting or leverage). Pure, deterministic pandas / numpy functions.

Every rule reads only the bars it is handed and acts on CLOSED bars; the caller fills the order at the NEXT bar's open.
Daily frames: columns Time, Open, High, Low, Close, Volume (Time = tz-naive date). Intraday: 5-minute bars, Time = bar START in
US/Eastern wall-clock (tz-naive).

    us_52w   52-week-high momentum breakout (swing)        scan(daily, held, equity, cfg)
    us_dual  dual-momentum ETF rotation (monthly/weekly)   target_weights(daily, today, cfg), rebalance_orders(...)
    us_orb   opening-range breakout on mega-cap tech       orb_signal(df_today, prev_close, position, cfg, now)
    us_rsi2  RSI(2) mean reversion on SPY / QQQ            rsi2_signal(df, position, cfg)

Nothing here is a claim of profitability: these are rule sets to test (us/backtest.py) before any money is risked.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, fields

import numpy as np
import pandas as pd

OHLCV = ["Time", "Open", "High", "Low", "Close", "Volume"]


# ───────────────────────────────────────────────────────────── helpers
def _chk(cond: bool, msg: str) -> None:
    if not cond:
        raise ValueError(msg)


class _Cfg:
    def validate(self) -> "_Cfg":
        return self

    def public(self) -> dict:
        return {k: list(v) if isinstance(v, tuple) else v for k, v in asdict(self).items()}

    @classmethod
    def from_dict(cls, d: dict | None):
        d = dict(d or {})
        bad = set(d) - {f.name for f in fields(cls)}
        _chk(not bad, f"unknown setting(s): {sorted(bad)}")
        c = cls(**{k: tuple(v) if isinstance(v, list) else v for k, v in d.items()})
        c.validate()
        return c


def prep(df: pd.DataFrame) -> pd.DataFrame:
    """Sorted by time, tz-naive, one row per Time (last wins), plain RangeIndex."""
    d = df[OHLCV].copy()
    d["Time"] = pd.to_datetime(d["Time"])
    if d["Time"].dt.tz is not None:
        d["Time"] = d["Time"].dt.tz_localize(None)
    return d.sort_values("Time").drop_duplicates("Time", keep="last").reset_index(drop=True)


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def _rsi_value(ag: float, al: float) -> float:
    if al == 0:
        return 50.0 if ag == 0 else 100.0
    return 100.0 - 100.0 / (1.0 + ag / al)


def rsi_wilder(close: pd.Series, n: int = 2) -> pd.Series:
    """Wilder RSI: first average = simple mean of the first n changes, then avg = (avg*(n-1) + x) / n. NaN for the first n bars."""
    c = close.to_numpy(float)
    out = np.full(len(c), np.nan)
    if len(c) > n:
        d = np.diff(c)
        g, lo = np.where(d > 0, d, 0.0), np.where(d < 0, -d, 0.0)
        ag, al = g[:n].mean(), lo[:n].mean()
        out[n] = _rsi_value(ag, al)
        for i in range(n + 1, len(c)):
            ag = (ag * (n - 1) + g[i - 1]) / n
            al = (al * (n - 1) + lo[i - 1]) / n
            out[i] = _rsi_value(ag, al)
    return pd.Series(out, index=close.index)


def _ok(x) -> bool:
    return x is not None and not (isinstance(x, float) and math.isnan(x))


# ═══════════════════════════════════════════════════════ 1. us_52w
@dataclass
class W52Config(_Cfg):
    near_pct: float = 2.0          # close within this % of the 252-day high
    vol_mult: float = 1.2          # volume >= this x the prior 50-day average volume
    min_dollar_vol: float = 50e6   # 50-day average dollar volume
    max_positions: int = 5
    position_pct: float = 15.0     # cap per position, % of equity (equal weight is 100/max_positions)
    min_order_usd: float = 1000.0  # smaller orders are skipped: the $1 minimum fee would eat them
    stop_pct: float = 7.0          # initial trailing floor below entry
    hard_stop_pct: float = 10.0    # close below entry by this much always exits
    ema_exit: int = 20

    def validate(self):
        _chk(0 < self.near_pct <= 10, "near_pct must be in (0, 10]")
        _chk(self.vol_mult >= 1.0, "vol_mult must be >= 1")
        _chk(self.min_dollar_vol >= 0, "min_dollar_vol must be >= 0")
        _chk(1 <= self.max_positions <= 20, "max_positions must be 1..20")
        _chk(0 < self.position_pct <= 25, "position_pct must be in (0, 25]")
        _chk(self.min_order_usd >= 100, "min_order_usd must be >= 100")
        _chk(0 < self.stop_pct <= 15, "stop_pct must be in (0, 15]")
        _chk(self.stop_pct <= self.hard_stop_pct <= 20, "hard_stop_pct must be in [stop_pct, 20]")
        _chk(2 <= self.ema_exit <= 100, "ema_exit must be 2..100")
        return self


def features_52w(df: pd.DataFrame, cfg: W52Config) -> pd.DataFrame:
    """Per-bar features; every column at row t uses bars <= t only. `cand` = all entry filters pass at the close of row t."""
    d = prep(df)
    c, v = d["Close"], d["Volume"]
    f = pd.DataFrame({
        "Time": d["Time"], "close": c, "volume": v,
        "high252": d["High"].rolling(252, min_periods=252).max(),
        "sma200": sma(c, 200),
        "vavg50": v.rolling(50, min_periods=50).mean().shift(1),
        "dvol50": (c * v).rolling(50, min_periods=50).mean(),
        "ret126": c / c.shift(126) - 1,
        "ema_exit": ema(c, cfg.ema_exit),
    })
    f["dist_pct"] = (1 - f["close"] / f["high252"]) * 100
    f["cand"] = ((f["dist_pct"] <= cfg.near_pct) & (v >= cfg.vol_mult * f["vavg50"]) & (c > f["sma200"])
                 & (f["dvol50"] >= cfg.min_dollar_vol) & f["ret126"].notna()).fillna(False)
    return f


def decide_52w(rows: dict[str, dict], held: dict[str, dict], equity: float, cfg: W52Config) -> dict:
    """rows: symbol -> last feature row (features_52w). held: symbol -> {entry, qty}."""
    sells = []
    for sym, h in held.items():
        r = rows.get(sym)
        if not r or not _ok(r["close"]):
            continue
        entry, close = float(h["entry"]), float(r["close"])
        if close < entry * (1 - cfg.hard_stop_pct / 100):
            sells.append({"symbol": sym, "reason": f"Hard stop: close {close:.2f} < entry {entry:.2f} - {cfg.hard_stop_pct:g}%"})
            continue
        floor = entry * (1 - cfg.stop_pct / 100)
        if _ok(r["ema_exit"]):
            floor = max(floor, float(r["ema_exit"]))
        if close < floor:
            sells.append({"symbol": sym, "reason": f"Trailing stop: close {close:.2f} < {floor:.2f}"})
    sold = {s["symbol"] for s in sells}
    cands = sorted(((s, r) for s, r in rows.items() if r["cand"] and s not in held), key=lambda x: -x[1]["ret126"])
    slots = max(0, cfg.max_positions - (len(held) - len(sold)))
    usd = min(equity / cfg.max_positions, equity * cfg.position_pct / 100)
    buys = []
    if usd >= cfg.min_order_usd:
        for s, r in cands[:slots]:
            buys.append({"symbol": s, "ref_price": float(r["close"]), "usd": round(usd, 2),
                         "reason": f"52w breakout: {r['dist_pct']:.1f}% below 252d high, 6m return {r['ret126'] * 100:.0f}%, "
                                   f"volume {r['volume'] / r['vavg50']:.1f}x avg"})
    picked = {b["symbol"] for b in buys}
    watch = sorted(({"symbol": s, "dist_pct": round(float(r["dist_pct"]), 2), "candidate": bool(r["cand"])}
                    for s, r in rows.items() if s not in held and s not in picked and _ok(r["dist_pct"])
                    and r["dist_pct"] <= 5 and _ok(r["sma200"]) and r["close"] > r["sma200"]), key=lambda w: w["dist_pct"])
    return {"buys": buys, "sells": sells, "watch": watch[:10]}


def scan(daily: dict[str, pd.DataFrame], held: dict[str, dict], equity: float, cfg: W52Config | None = None) -> dict:
    """Decisions at the latest closed daily bar of each symbol -> orders for the next open."""
    cfg = (cfg or W52Config()).validate()
    rows = {}
    for sym, df in daily.items():
        f = features_52w(df, cfg)
        if len(f):
            rows[sym] = f.iloc[-1].to_dict()
    return decide_52w(rows, held, float(equity), cfg)


# ═══════════════════════════════════════════════════════ 2. us_dual
@dataclass
class DualConfig(_Cfg):
    symbols: tuple = ("SPY", "QQQ", "TLT", "GLD")
    cash_symbol: str = "SGOV"
    cash_fallback: str = "SHV"
    top_n: int = 2
    lookbacks: tuple = (63, 126)   # score = average return over these many trading days
    sma_days: int = 200            # a pick must also trade above its 200-day SMA (absolute-momentum + trend gate)
    rebalance: str = "monthly"     # first trading day of the month ('weekly': of the ISO week)
    min_order_usd: float = 1000.0
    min_change_pct: float = 10.0   # leave a holding alone unless it is off target by this % of the target value

    def validate(self):
        _chk(len(self.symbols) >= 2 and len(set(self.symbols)) == len(self.symbols), "symbols: need 2+ distinct ETFs")
        _chk(1 <= self.top_n <= len(self.symbols), "top_n must be 1..len(symbols)")
        _chk(len(self.lookbacks) >= 1 and all(isinstance(x, int) and 20 <= x <= 400 for x in self.lookbacks), "lookbacks: ints 20..400")
        _chk(50 <= self.sma_days <= 400, "sma_days must be 50..400")
        _chk(self.rebalance in ("monthly", "weekly"), "rebalance must be 'monthly' or 'weekly'")
        _chk(self.min_order_usd >= 100, "min_order_usd must be >= 100")
        _chk(0 <= self.min_change_pct <= 50, "min_change_pct must be 0..50")
        _chk(self.cash_symbol not in self.symbols and self.cash_fallback not in self.symbols, "cash ETFs must not be risk symbols")
        return self


def is_rebalance_day(today, prev, cfg: DualConfig) -> bool:
    """True on the first trading day of the month / ISO week. `prev` = the previous trading day (None = first ever)."""
    if prev is None:
        return True
    today, prev = pd.Timestamp(today), pd.Timestamp(prev)
    if cfg.rebalance == "monthly":
        return (today.year, today.month) != (prev.year, prev.month)
    return tuple(today.isocalendar())[:2] != tuple(prev.isocalendar())[:2]


def target_weights(daily: dict[str, pd.DataFrame], today, cfg: DualConfig | None = None) -> dict[str, float]:
    """
    Weights to hold after the close of `today` (bars after `today` are ignored). A symbol is picked if its score
    (mean of the lookback returns) is > 0 AND its close is above its SMA(sma_days); the best `top_n` picks get 1/top_n each.
    Every unfilled slot goes to the cash ETF (SGOV, else SHV). All scores negative -> 100% cash ETF.
    A symbol whose last bar is more than 5 days old is treated as unavailable.
    """
    cfg = (cfg or DualConfig()).validate()
    today = pd.Timestamp(today)

    def last_bars(sym):
        if sym not in daily:
            return None
        d = prep(daily[sym])
        d = d[d["Time"] <= today]
        return d if len(d) and d["Time"].iloc[-1] >= today - pd.Timedelta(days=5) else None

    scored = []
    for sym in cfg.symbols:
        d = last_bars(sym)
        if d is None or len(d) <= max(max(cfg.lookbacks), cfg.sma_days):
            continue
        c = d["Close"]
        score = float(np.mean([c.iloc[-1] / c.iloc[-1 - n] - 1 for n in cfg.lookbacks]))
        if score > 0 and c.iloc[-1] > c.iloc[-cfg.sma_days:].mean():
            scored.append((score, sym))
    picks = [s for _, s in sorted(scored, reverse=True)[:cfg.top_n]]
    w = {s: 1.0 / cfg.top_n for s in picks}
    spare = 1.0 - len(picks) / cfg.top_n
    if spare > 1e-9:
        cash = next((s for s in (cfg.cash_symbol, cfg.cash_fallback) if last_bars(s) is not None), None)
        if cash:
            w[cash] = spare
    return w


def rebalance_orders(target: dict[str, float], holdings_usd: dict[str, float], equity: float,
                     cfg: DualConfig | None = None) -> list[dict]:
    """
    Sells first, then buys: [{symbol, side, usd, reason}]. Full exits always trade. A position that stays in the target is only
    resized when it is off by >= min_change_pct of its target value; every partial / new order must be >= min_order_usd.
    """
    cfg = (cfg or DualConfig()).validate()
    sells, buys = [], []
    for sym in sorted(set(target) | set(holdings_usd)):
        cur, want = float(holdings_usd.get(sym, 0.0)), float(target.get(sym, 0.0)) * equity
        diff = want - cur
        if want <= 0:
            if cur > 0:
                sells.append({"symbol": sym, "side": "SELL", "usd": round(cur, 2), "reason": "Not in target: exit"})
            continue
        if abs(diff) < cfg.min_order_usd:
            continue
        if cur > 0 and abs(diff) < cfg.min_change_pct / 100 * want:
            continue
        (buys if diff > 0 else sells).append({"symbol": sym, "side": "BUY" if diff > 0 else "SELL", "usd": round(abs(diff), 2),
                                              "reason": "Rebalance to target"})
    return sells + buys


# ═══════════════════════════════════════════════════════ 3. us_orb
@dataclass
class OrbConfig(_Cfg):
    symbols: tuple = ("AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META")
    bar_min: int = 5
    range_min: int = 30
    vol_mult: float = 1.0           # breakout bar volume >= this x the average range-bar volume
    no_entry_last_min: int = 90     # no entry on a bar ending in the last 90 minutes of the session
    open_min: int = 570             # 09:30 ET, minutes since midnight
    close_min: int = 960            # 16:00
    flatten_min: int = 950          # 15:50: sell at the next open
    rr: float = 2.0
    max_loss_pct: float = 1.0       # stop is never more than this far below the entry
    risk_pct: float = 0.5           # equity risked per trade (entry - stop)
    position_pct: float = 20.0
    max_positions: int = 3
    min_order_usd: float = 500.0

    def validate(self):
        _chk(len(self.symbols) >= 1, "symbols required")
        _chk(self.bar_min in (1, 5, 15), "bar_min must be 1, 5 or 15")
        _chk(self.range_min >= self.bar_min and self.range_min % self.bar_min == 0 and self.range_min <= 90,
             "range_min must be a multiple of bar_min, <= 90")
        _chk(0.5 <= self.vol_mult <= 5, "vol_mult must be in [0.5, 5]")
        _chk(0 <= self.no_entry_last_min <= 240, "no_entry_last_min must be 0..240")
        _chk(0 <= self.open_min < self.flatten_min < self.close_min <= 1440, "need open < flatten < close")
        _chk(1 <= self.rr <= 5, "rr must be 1..5")
        _chk(0 < self.max_loss_pct <= 3, "max_loss_pct must be in (0, 3]")
        _chk(0 < self.risk_pct <= 1, "risk_pct must be in (0, 1]")
        _chk(0 < self.position_pct <= 34, "position_pct must be in (0, 34]")
        _chk(1 <= self.max_positions <= 6, "max_positions must be 1..6")
        _chk(self.min_order_usd >= 0, "min_order_usd must be >= 0")
        return self


def orb_levels(range_high: float, range_low: float, ref: float, cfg: OrbConfig) -> tuple[float, float]:
    """(stop, target) for an entry at `ref`: stop = range midpoint but never more than max_loss_pct below; target = rr x risk."""
    stop = max((range_high + range_low) / 2, ref * (1 - cfg.max_loss_pct / 100))
    return stop, ref + cfg.rr * (ref - stop)


def orb_signal(df_today: pd.DataFrame, prev_close: float | None, position: dict | None, cfg: OrbConfig,
               now, traded_today: bool = False) -> dict:
    """
    Decide on the latest CLOSED bar of today's session (bars whose start + bar_min <= now); the order fills at the next open.
    position: None, or {entry, stop?, target?}. Entry needs prev_close (the stock must close above it) and traded_today False.
    Returns {action: BUY|SELL|HOLD, reason, stop, target} (+ range_high / range_low on BUY).
    """
    def out(a, why, stop=None, target=None, **kw):
        return {"action": a, "reason": why, "stop": stop, "target": target, **kw}

    now = pd.Timestamp(now)
    mins = now.hour * 60 + now.minute
    d = prep(df_today)
    mod = d["Time"].dt.hour * 60 + d["Time"].dt.minute
    bar = pd.Timedelta(minutes=cfg.bar_min)
    d = d[(d["Time"].dt.normalize() == now.normalize()) & (mod >= cfg.open_min) & (mod < cfg.close_min) & (d["Time"] + bar <= now)]
    if d.empty:
        return out("HOLD", "no closed bar yet")
    d = d.reset_index(drop=True)
    last_close = float(d["Close"].iloc[-1])
    start = d["Time"].dt.normalize() + pd.Timedelta(minutes=cfg.open_min)
    rb = d[d["Time"] < start + pd.Timedelta(minutes=cfg.range_min)]
    have_range = len(rb) >= cfg.range_min // cfg.bar_min
    rh, rl = (float(rb["High"].max()), float(rb["Low"].min())) if len(rb) else (None, None)

    if position is not None:
        entry = float(position["entry"])
        stop, target = position.get("stop"), position.get("target")
        if stop is None:
            stop = max((rh + rl) / 2, entry * (1 - cfg.max_loss_pct / 100)) if have_range else entry * (1 - cfg.max_loss_pct / 100)
        if target is None:
            target = entry + cfg.rr * (entry - stop)
        if mins >= cfg.flatten_min:
            return out("SELL", "Flatten before the close", stop, target)
        if last_close < stop:
            return out("SELL", f"Stop: bar closed {last_close:.2f} < {stop:.2f}", stop, target)
        if last_close >= target:
            return out("SELL", f"Target {cfg.rr:g}R: bar closed {last_close:.2f} >= {target:.2f}", stop, target)
        return out("HOLD", "in trade", stop, target)

    if traded_today:
        return out("HOLD", "already traded this symbol today")
    if mins >= cfg.flatten_min:
        return out("HOLD", "session ending")
    if not have_range:
        return out("HOLD", "opening range incomplete")
    last = d.iloc[-1]
    if last["Time"] < start.iloc[-1] + pd.Timedelta(minutes=cfg.range_min):
        return out("HOLD", "still inside the opening range")
    bar_end = int((last["Time"] + bar).hour * 60 + (last["Time"] + bar).minute)
    if bar_end > cfg.close_min - cfg.no_entry_last_min:
        return out("HOLD", f"no new entries in the last {cfg.no_entry_last_min} minutes")
    if prev_close is None or not _ok(float(prev_close)):
        return out("HOLD", "no previous close")
    avg_vol = float(rb["Volume"].mean())
    if not (last_close > rh):
        return out("HOLD", "no close above the range high")
    if not (avg_vol > 0 and float(last["Volume"]) >= cfg.vol_mult * avg_vol):
        return out("HOLD", "breakout volume too low")
    if not (last_close > float(prev_close)):
        return out("HOLD", "below the previous close")
    stop, target = orb_levels(rh, rl, last_close, cfg)
    if stop >= last_close:
        return out("HOLD", "no room for a stop")
    return out("BUY", f"Closed {last_close:.2f} above range high {rh:.2f}", stop, target, range_high=rh, range_low=rl)


# ═══════════════════════════════════════════════════════ 4. us_rsi2
@dataclass
class Rsi2Config(_Cfg):
    symbols: tuple = ("SPY", "QQQ")
    sma_days: int = 200
    entry_rsi: float = 10.0
    exit_rsi: float = 70.0
    max_hold_days: int = 10
    stop_pct: float = 6.0
    position_pct: float = 45.0
    min_order_usd: float = 1000.0

    def validate(self):
        _chk(len(self.symbols) >= 1, "symbols required")
        _chk(50 <= self.sma_days <= 400, "sma_days must be 50..400")
        _chk(0 < self.entry_rsi <= 30, "entry_rsi must be in (0, 30]")
        _chk(50 <= self.exit_rsi < 100, "exit_rsi must be in [50, 100)")
        _chk(1 <= self.max_hold_days <= 30, "max_hold_days must be 1..30")
        _chk(0 < self.stop_pct <= 15, "stop_pct must be in (0, 15]")
        _chk(0 < self.position_pct <= 50, "position_pct must be in (0, 50]")
        _chk(self.min_order_usd >= 100, "min_order_usd must be >= 100")
        return self


def rsi2_features(df: pd.DataFrame, cfg: Rsi2Config) -> pd.DataFrame:
    d = prep(df)
    return pd.DataFrame({"Time": d["Time"], "close": d["Close"], "sma": sma(d["Close"], cfg.sma_days), "rsi": rsi_wilder(d["Close"], 2)})


def decide_rsi2(row: dict, position: dict | None, cfg: Rsi2Config) -> dict:
    """row: last feature row. position: None or {entry, held_days} (trading days held, entry day counted)."""
    close, rsi, trend = row["close"], row["rsi"], row["sma"]
    if position is not None:
        entry = float(position["entry"])
        stop = entry * (1 - cfg.stop_pct / 100)
        if close < stop:
            return {"action": "SELL", "reason": f"Stop: close {close:.2f} < {stop:.2f}", "stop": stop}
        if _ok(rsi) and rsi > cfg.exit_rsi:
            return {"action": "SELL", "reason": f"RSI(2) {rsi:.1f} > {cfg.exit_rsi:g}", "stop": stop}
        if int(position.get("held_days", 0)) >= cfg.max_hold_days:
            return {"action": "SELL", "reason": f"Time stop: {cfg.max_hold_days} days", "stop": stop}
        return {"action": "HOLD", "reason": "in trade", "stop": stop}
    if _ok(rsi) and _ok(trend) and close > trend and rsi < cfg.entry_rsi:
        return {"action": "BUY", "reason": f"RSI(2) {rsi:.1f} < {cfg.entry_rsi:g} above the {cfg.sma_days}d SMA",
                "stop": close * (1 - cfg.stop_pct / 100)}
    return {"action": "HOLD", "reason": "no setup", "stop": None}


def rsi2_signal(df: pd.DataFrame, position: dict | None, cfg: Rsi2Config | None = None) -> dict:
    """Signal at the last closed daily bar of `df` -> {action: BUY|SELL|HOLD, reason, stop}; fills at the next open."""
    cfg = (cfg or Rsi2Config()).validate()
    f = rsi2_features(df, cfg)
    if f.empty:
        return {"action": "HOLD", "reason": "no data", "stop": None}
    return decide_rsi2(f.iloc[-1].to_dict(), position, cfg)


# ═══════════════════════════════════════════════════════ registry
US_SYSTEMS: dict[str, dict] = {
    "us_52w": {"label": "52-week high momentum breakout", "kind": "swing", "config": W52Config,
               "about": "Buys US stocks closing within 2% of their 52-week high on heavy volume above the 200-day average, up to 5 "
                        "positions. Exits on a close below a trailing floor (20-day EMA / 7% under entry) or 10% under entry."},
    "us_dual": {"label": "Dual-momentum ETF rotation", "kind": "rotation", "config": DualConfig,
                "about": "Monthly: holds the 2 best of SPY, QQQ, TLT, GLD by 3/6-month momentum if they are rising and above the "
                         "200-day average; the rest sits in SGOV (cash ETF)."},
    "us_orb": {"label": "Opening range breakout (mega-cap tech)", "kind": "intraday", "config": OrbConfig,
               "about": "Buys a 5-minute close above the first 30-minute high, stop at the range midpoint (max 1% loss), 2R target, "
                        "flat by 15:50 ET. One trade per stock per day."},
    "us_rsi2": {"label": "RSI(2) mean reversion (SPY, QQQ)", "kind": "meanrev", "config": Rsi2Config,
                "about": "Buys a sharp 2-day dip (RSI(2) < 10) in an uptrend (above the 200-day average), sells on RSI(2) > 70, "
                         "after 10 days or at a 6% stop."},
}
for _id, _s in US_SYSTEMS.items():
    _s["defaults"] = _s["config"]().validate().public()


def make_config(system_id: str, cfg=None):
    """A validated config object from None (defaults), a dict of overrides, or a config instance."""
    _chk(system_id in US_SYSTEMS, f"unknown system {system_id!r}")
    cls = US_SYSTEMS[system_id]["config"]
    if isinstance(cfg, cls):
        return cfg.validate()
    return cls.from_dict(cfg)
