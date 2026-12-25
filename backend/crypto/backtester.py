"""
Crypto futures backtest — 9/21 EMA crossover with a 200 EMA trend filter, on Mudrex's public candles.

    python -m crypto.backtester                       # BTCUSDT + ETHUSDT, 1h, last 365 days
    python -m crypto.backtester --symbols SOLUSDT --days 730 --leverage 2

Event-driven, one bar at a time, so nothing from the future leaks in:
  - indicators on bar i use only bars <= i (EMAs / ATR are recursive)
  - a signal on bar i's CLOSE is traded at bar i+1's OPEN (the live bot also sends a market order right after
    the close), with slippage against us and taker fees on both sides (0.12 % round trip by default)
  - the stop-loss (2 × ATR(14) from entry, exchange-side when live) is checked against every later bar's
    low / high; if a bar OPENS beyond it, the fill is that open (gap)
  - an opposite 9/21 crossover on a closed bar exits at the next open (and may enter the other way)

Sizing: risk RISK_PER_TRADE_PCT of equity per trade (quantity = risk ÷ stop distance), capped at
equity × leverage of position value. Funding fees and liquidation are not modelled (a 2 × ATR stop sits far
inside the liquidation price at 2–3× leverage).
"""
from __future__ import annotations

import argparse
import logging
import random
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import requests

from .config import KLINE_MAX_PER_CALL, KLINE_URL, LOGGER, NATIVE_TIMEFRAMES, CryptoConfig

log = logging.getLogger(LOGGER)

COLS = ["time", "open", "high", "low", "close", "volume"]


# ─────────────────────────────────────────────────────────────── HTTP with backoff
def with_backoff(fn, *, what: str, attempts: int = 5, base: float = 1.0, retry_if=None):
    """
    Call fn(); on a rate limit (429 / Retry-After), a busy asset (423), a 5xx or a network drop, wait
    base × 2^n seconds (+ jitter, or Retry-After) and try again. Other errors are raised at once.
    """
    for n in range(attempts):
        try:
            return fn()
        except Exception as exc:   # noqa: BLE001 — classified below
            retry, wait = _retryable(exc)
            if retry_if is not None:
                retry = retry and retry_if(exc)
            if not retry or n == attempts - 1:
                log.error("[%s] failed: %s", what, exc)
                raise
            wait = wait if wait is not None else base * (2 ** n) + random.uniform(0, 0.5)
            log.warning("[%s] %s — retry %d/%d in %.1fs", what, exc, n + 1, attempts - 1, wait)
            time.sleep(wait)
    raise RuntimeError("unreachable")


def http_status(exc: Exception) -> int | None:
    """The HTTP status of a failed call. (MudrexAPIError.code is Mudrex's own error code, not the HTTP status.)"""
    resp = getattr(exc, "response", None)
    status = getattr(resp, "status_code", None)
    if isinstance(status, int):
        return status
    code = getattr(exc, "code", None)
    return code if isinstance(code, int) and 100 <= code < 600 else None


def _retryable(exc: Exception) -> tuple[bool, float | None]:
    code = http_status(exc)
    retry_after = getattr(exc, "retry_after", None)
    if isinstance(exc, (requests.ConnectionError, requests.Timeout)):
        return True, None
    if exc.__class__.__name__ == "MudrexRequestError":
        return True, None
    if code == 429:
        return True, float(retry_after) if retry_after else None
    if code == 423 or (isinstance(code, int) and code >= 500):
        return True, None
    return False, None


class KlineError(RuntimeError):
    pass


# ─────────────────────────────────────────────────────────────── candles
def asset_name(symbol: str) -> str:
    """BTCUSDT -> BTC/USDT (the kline endpoint's format)."""
    s = symbol.upper().replace("/", "")
    return f"{s[:-4]}/USDT"


_M1: dict[str, pd.DataFrame] = {}      # closed 1-minute candles per symbol (history only — never the forming one)
_M1_LOCK = threading.Lock()
M1_KEEP = 20_000                         # ~14 days of 1-minute candles per symbol: covers the bot's 45m window
                                         # (405 × 45 min); compact float32 → ~0.6 MB a coin, ~56 MB for 100 coins


def fetch_klines(symbol: str, aggregation: str, bar_seconds: int, start: int, end: int,
                 session: requests.Session | None = None) -> pd.DataFrame:
    """Candles of any app timeframe: Mudrex's own (1m / 1h / 4h) or built from 1m / 1h candles."""
    if aggregation in NATIVE_TIMEFRAMES:
        return _fetch_native(symbol, aggregation, bar_seconds, start, end, session)
    src = "1m" if bar_seconds < 3600 else "1h"
    src_sec = NATIVE_TIMEFRAMES[src]
    from_ = start // bar_seconds * bar_seconds                  # whole buckets
    raw = _minutes(symbol, from_, end, session) if src == "1m" else _fetch_native(symbol, src, src_sec, from_, end, session)
    return resample(raw, bar_seconds, from_)


def resample(raw: pd.DataFrame, bar_seconds: int, from_: int | None = None) -> pd.DataFrame:
    """Group candles into bar_seconds buckets aligned to UTC (open first, high max, low min, close last, volume sum)."""
    if raw.empty:
        return raw
    d = raw.copy()
    d["bucket"] = d["ts"] // bar_seconds * bar_seconds
    if from_ is not None:
        d = d[d["bucket"] >= from_]
    g = d.groupby("bucket", sort=True)
    out = pd.DataFrame({"open": g["open"].first(), "high": g["high"].max(), "low": g["low"].min(),
                        "close": g["close"].last(), "volume": g["volume"].sum()}).reset_index()
    out = out.rename(columns={"bucket": "ts"})
    out["time"] = pd.to_datetime(out["ts"], unit="s", utc=True)
    return out[["time", "open", "high", "low", "close", "volume", "ts"]].reset_index(drop=True)


def _minutes(symbol: str, start: int, end: int, session=None) -> pd.DataFrame:
    """1-minute candles [start, end]: closed ones come from memory, only the newer ones are downloaded."""
    with _M1_LOCK:
        have = _M1.get(symbol)
    if have is not None:
        have = have.astype({c: "float64" for c in COLS[1:]})
        have["time"] = pd.to_datetime(have["ts"], unit="s", utc=True)
    fetch_from = start
    if have is not None and len(have) and int(have["ts"].iloc[0]) <= start:
        fetch_from = int(have["ts"].iloc[-1]) + 60
    new = None
    if fetch_from <= end:
        try:
            new = _fetch_native(symbol, "1m", 60, fetch_from, end, session)
        except KlineError:
            if fetch_from == start:      # nothing in memory either: really no candles
                raise                    # (else: no minute has closed since the last call — memory is enough)
    parts = [x for x in (have if fetch_from != start else None, new) if x is not None and len(x)]
    if not parts:
        raise KlineError(f"No candles for {symbol} — check the symbol")
    allm = pd.concat(parts).drop_duplicates("ts", keep="last").sort_values("ts").reset_index(drop=True)
    closed = allm[allm["ts"] + 60 <= time.time()].iloc[-M1_KEEP:]
    compact = closed[["ts", *COLS[1:]]].astype({c: "float32" for c in COLS[1:]}).reset_index(drop=True)
    with _M1_LOCK:
        _M1[symbol] = compact
    return allm[(allm["ts"] >= start) & (allm["ts"] <= end)].reset_index(drop=True)


def _fetch_native(symbol: str, aggregation: str, bar_seconds: int, start: int, end: int,
                  session: requests.Session | None = None) -> pd.DataFrame:
    """
    OHLCV candles [start, end] (epoch seconds, UTC) from GET /fapi/v1/price/kline — public, no authentication.
    Pages through the 1,440-candles-per-call limit. Columns: time (UTC datetime), open, high, low, close, volume.
    """
    http = session or requests
    asset = asset_name(symbol)
    rows: list[list] = []
    t = start
    while t <= end:
        chunk_end = min(end, t + bar_seconds * (KLINE_MAX_PER_CALL - 1))
        params = {"assets": asset, "aggregation": aggregation, "start_time": t, "end_time": max(chunk_end, t + 1)}

        def call():
            r = http.get(KLINE_URL, params=params, timeout=15)
            if r.status_code == 429 or r.status_code >= 500:
                err = requests.HTTPError(f"HTTP {r.status_code}", response=r)
                err.code = r.status_code                       # type: ignore[attr-defined]
                err.retry_after = r.headers.get("Retry-After")  # type: ignore[attr-defined]
                raise err
            body = r.json()
            if not body.get("success"):
                raise KlineError("; ".join(e.get("text", "") for e in body.get("errors", [])) or f"HTTP {r.status_code}")
            return (body.get("data") or {}).get("asset_ticks") or {}

        ticks = with_backoff(call, what=f"kline {symbol}")
        rows += ticks.get(asset.lower(), [])
        t = chunk_end + bar_seconds
    if not rows:
        raise KlineError(f"No candles for {symbol} — check the symbol")
    df = pd.DataFrame([r[:6] for r in rows], columns=COLS)
    df = df.drop_duplicates("time").sort_values("time").reset_index(drop=True)
    df["ts"] = df["time"].astype("int64")                      # candle OPEN time, epoch seconds (UTC)
    df["time"] = pd.to_datetime(df["ts"], unit="s", utc=True)
    df[COLS[1:]] = df[COLS[1:]].astype(float)
    return df


def closed_only(df: pd.DataFrame, bar_seconds: int, now: float | None = None) -> pd.DataFrame:
    """Drop the candle that is still forming: a candle is closed once open time + bar length <= now."""
    now = time.time() if now is None else now
    opened = df["ts"] if "ts" in df else df["time"].map(lambda t: int(t.timestamp()))
    return df[opened + bar_seconds <= now].reset_index(drop=True)


# ─────────────────────────────────────────────────────────────── indicators + signals
def add_indicators(df: pd.DataFrame, cfg: CryptoConfig) -> pd.DataFrame:
    """EMA 9 / 21 / 200, ATR(14) (Wilder) and the crossover / entry flags. Each row uses only itself and earlier rows."""
    d = df.copy()
    c = d["close"]
    d["ema_fast"] = c.ewm(span=cfg.ema_fast, adjust=False, min_periods=cfg.ema_fast).mean()
    d["ema_slow"] = c.ewm(span=cfg.ema_slow, adjust=False, min_periods=cfg.ema_slow).mean()
    d["ema_trend"] = c.ewm(span=cfg.ema_trend, adjust=False, min_periods=cfg.ema_trend).mean()
    prev_close = c.shift(1)
    tr = pd.concat([d["high"] - d["low"], (d["high"] - prev_close).abs(), (d["low"] - prev_close).abs()], axis=1).max(axis=1)
    d["atr"] = tr.ewm(alpha=1 / cfg.atr_period, adjust=False, min_periods=cfg.atr_period).mean()
    above = d["ema_fast"] > d["ema_slow"]
    was_above = above.shift(1, fill_value=False)
    ready = d["ema_slow"].notna() & d["ema_slow"].shift(1).notna()
    d["cross_up"] = ready & above & ~was_above
    d["cross_down"] = ready & ~above & was_above & d["ema_fast"].notna()
    trend_ok = d["ema_trend"].notna() & d["atr"].notna()
    d["long_entry"] = d["cross_up"] & trend_ok & (c > d["ema_trend"])
    d["short_entry"] = d["cross_down"] & trend_ok & (c < d["ema_trend"])
    from .strategies import apply

    d = apply(d, cfg)                         # donchian / supertrend / momentum replace the four flags
    if getattr(cfg, "spot", False):          # coin-style: buy and sell only — never short
        d["short_entry"] = False
    return d


def latest_signal(d: pd.DataFrame) -> dict:
    """What the most recently CLOSED candle says (call with closed candles + add_indicators)."""
    r = d.iloc[-1]
    num = lambda x: None if pd.isna(x) else round(float(x), 6)  # noqa: E731
    return {
        "candle_time": r["time"].isoformat(), "close": num(r["close"]),
        "ema_fast": num(r["ema_fast"]), "ema_slow": num(r["ema_slow"]), "ema_trend": num(r["ema_trend"]), "atr": num(r["atr"]),
        "cross_up": bool(r["cross_up"]), "cross_down": bool(r["cross_down"]),
        "entry": "LONG" if r["long_entry"] else "SHORT" if r["short_entry"] else None,
        "trend": None if pd.isna(r["ema_trend"]) else ("up" if r["close"] > r["ema_trend"] else "down"),
    }


# ─────────────────────────────────────────────────────────────── the backtest
@dataclass
class Trade:
    side: str
    entry_time: pd.Timestamp
    entry: float
    qty: float
    stop: float
    exit_time: pd.Timestamp | None = None
    exit: float | None = None
    reason: str = ""
    pnl: float = 0.0
    fees: float = 0.0
    initial_stop: float = 0.0         # the stop at entry (a stop above it, for a LONG, is the trailing stop)
    best: float = 0.0                 # best price since entry (highest high / lowest low)

    def to_dict(self) -> dict:
        f = lambda x, n: round(float(x), n)  # noqa: E731 — plain floats (JSON), not numpy
        return {"side": self.side, "entry_time": self.entry_time.isoformat(), "entry": f(self.entry, 6),
                "qty": f(self.qty, 8), "stop": f(self.stop, 6),
                "exit_time": self.exit_time.isoformat() if self.exit_time is not None else None,
                "exit": f(self.exit, 6) if self.exit is not None else None, "reason": self.reason,
                "pnl": f(self.pnl, 2), "fees": f(self.fees, 2),
                "pnl_pct": f(self.pnl / (self.entry * self.qty) * 100, 2) if self.qty else 0.0}


def backtest(df: pd.DataFrame, cfg: CryptoConfig, capital: float = 10_000.0, trade_from: pd.Timestamp | None = None) -> dict:
    """
    Run the rules over closed candles `df`. Money is in the quote currency (USDT); results are percentages.
    Candles before `trade_from` only warm the indicators up (no trades, not in the equity curve).
    """
    d = add_indicators(df, cfg)
    if trade_from is not None:
        live = (d["time"] >= trade_from).to_numpy()
        for col in ("long_entry", "short_entry"):
            d[col] = d[col] & live
    fee = cfg.fee_round_trip_pct / 2 / 100           # per side
    slip = cfg.slippage_pct / 100
    o, h, lo, cl = (d[k].to_numpy() for k in ("open", "high", "low", "close"))
    times = d["time"].tolist()
    long_e, short_e = d["long_entry"].to_numpy(), d["short_entry"].to_numpy()
    up, down, atr = d["cross_up"].to_numpy(), d["cross_down"].to_numpy(), d["atr"].to_numpy()

    cash = capital
    pos: Trade | None = None
    trades: list[Trade] = []
    curve = np.empty(len(d))
    pending_exit, pending_entry = False, None          # decided at a close, done at the next open
    funding_bar = cfg.funding_rate_8h_pct / 100 * cfg.bar_seconds / 28_800

    def close(i: int, raw_price: float, reason: str) -> None:
        nonlocal cash, pos
        assert pos is not None
        px = raw_price * (1 - slip) if pos.side == "LONG" else raw_price * (1 + slip)
        gross = (px - pos.entry) * pos.qty if pos.side == "LONG" else (pos.entry - px) * pos.qty
        exit_fee = px * pos.qty * fee
        pos.exit, pos.exit_time, pos.reason = px, times[i], reason
        pos.fees += exit_fee
        pos.pnl = gross - pos.fees
        cash += gross - exit_fee
        trades.append(pos)
        pos = None

    for i in range(len(d)):
        # 1. at the open: orders decided at the previous close
        if pending_exit and pos is not None:
            close(i, o[i], "Opposite signal")
        pending_exit = False
        if pending_entry and pos is None:
            side, stop_dist = pending_entry
            px = o[i] * (1 + slip) if side == "LONG" else o[i] * (1 - slip)
            equity = cash
            qty = (equity * cfg.risk_per_trade_pct / 100) / stop_dist
            qty = min(qty, equity * cfg.leverage / px)
            if qty > 0:
                stop = px - stop_dist if side == "LONG" else px + stop_dist
                pos = Trade(side, times[i], px, qty, stop, fees=px * qty * fee, initial_stop=stop, best=px)
                cash -= pos.fees
        pending_entry = None

        # 2. during the bar: the exchange-side stop-loss
        if pos is not None:
            kind = "Stop-loss" if pos.stop == pos.initial_stop else "Trailing stop"
            if pos.side == "LONG" and lo[i] <= pos.stop:
                close(i, min(o[i], pos.stop), kind + (" (gap)" if o[i] < pos.stop else ""))
            elif pos.side == "SHORT" and h[i] >= pos.stop:
                close(i, max(o[i], pos.stop), kind + (" (gap)" if o[i] > pos.stop else ""))
        # trailing stop: this bar's extreme moves the stop for the NEXT bars (never for the bar itself — no look-ahead)
        if pos is not None and cfg.trail_mult > 0:
            gap = cfg.trail_mult * abs(pos.entry - pos.initial_stop)
            if pos.side == "LONG":
                pos.best = max(pos.best, h[i])
                pos.stop = max(pos.stop, pos.best - gap)
            else:
                pos.best = min(pos.best, lo[i])
                pos.stop = min(pos.stop, pos.best + gap)

        # 3. at the close: signals (they act at the next open)
        if pos is not None and ((pos.side == "LONG" and down[i]) or (pos.side == "SHORT" and up[i])):
            pending_exit = True
        if (pos is None or pending_exit) and (long_e[i] or short_e[i]) and atr[i] > 0:
            side = "LONG" if long_e[i] else "SHORT"
            if pos is None or pos.side != side:
                pending_entry = (side, cfg.stop_distance(cl[i], atr[i]))

        if pos is not None and funding_bar:   # perpetual funding while held (a cost either way)
            f = pos.entry * pos.qty * funding_bar
            pos.fees += f
            cash -= f
        mtm = 0.0
        if pos is not None:
            mtm = (cl[i] - pos.entry) * pos.qty if pos.side == "LONG" else (pos.entry - cl[i]) * pos.qty
        curve[i] = cash + mtm

    if pos is not None:   # still open at the end: marked at the last close
        close(len(d) - 1, cl[-1], "Open at end")
        curve[-1] = cash
    first = int(np.argmax(d["time"] >= trade_from)) if trade_from is not None and (d["time"] >= trade_from).any() else 0
    curve, times = curve[first:], times[first:]
    return {"metrics": metrics(trades, curve, capital), "trades": [t.to_dict() for t in trades],
            "curve": curve, "times": times, "bars": len(curve)}


def metrics(trades: list[Trade], curve: np.ndarray, capital: float) -> dict:
    pnl = np.array([t.pnl for t in trades]) if trades else np.array([])
    wins, losses = pnl[pnl > 0], pnl[pnl <= 0]
    peak = np.maximum.accumulate(curve) if len(curve) else np.array([capital])
    dd = ((curve / peak) - 1).min() * 100 if len(curve) else 0.0
    gross_loss = -losses.sum()
    return {
        "net_return_pct": round(float(curve[-1] / capital - 1) * 100, 2) if len(curve) else 0.0,
        "win_rate_pct": round(len(wins) / len(pnl) * 100, 2) if len(pnl) else 0.0,
        "profit_factor": round(float(wins.sum() / gross_loss), 2) if gross_loss > 0 else None,
        "max_drawdown_pct": round(float(dd), 2),
        "total_trades": int(len(pnl)),
        "longs": sum(t.side == "LONG" for t in trades), "shorts": sum(t.side == "SHORT" for t in trades),
        "stop_losses": sum(t.reason.startswith("Stop") for t in trades),
        "trailing_stops": sum(t.reason.startswith("Trailing") for t in trades),
        "fees_pct_of_capital": round(float(sum(t.fees for t in trades)) / capital * 100, 2),
    }


def warmup_bars(cfg: CryptoConfig) -> int:
    """Candles before the first signal so the 200 EMA has settled (2× its length on built minute candles)."""
    return cfg.ema_trend * (2 if cfg.bar_seconds < 3600 else 3)


def run(cfg: CryptoConfig, days: int = 365, end: int | None = None, capital: float = 10_000.0) -> dict:
    """Fetch closed candles for every symbol and backtest each one on its own capital (coins in parallel)."""
    from concurrent.futures import ThreadPoolExecutor

    end = int(end or time.time())
    start = end - (days * 86400) - warmup_bars(cfg) * cfg.bar_seconds
    test_from = pd.Timestamp(end - days * 86400, unit="s", tz="UTC")

    def one(sym: str):
        with requests.Session() as s:
            df = closed_only(fetch_klines(sym, cfg.aggregation, cfg.bar_seconds, start, end, s), cfg.bar_seconds, end)
        res = backtest(df, cfg, capital, trade_from=test_from)
        res["from"], res["to"] = max(test_from, df["time"].iloc[0]).isoformat(), df["time"].iloc[-1].isoformat()
        return sym, res
    with ThreadPoolExecutor(max_workers=min(5, len(cfg.symbols)) or 1) as pool:
        return dict(pool.map(one, cfg.symbols))


def _print(results: dict, cfg: CryptoConfig) -> None:
    print(f"\n9/{cfg.ema_slow} EMA + {cfg.ema_trend} EMA filter · {cfg.timeframe} · leverage {cfg.leverage}x · "
          f"risk {cfg.risk_per_trade_pct}%/trade · fees {cfg.fee_round_trip_pct}% round trip + {cfg.slippage_pct}% slippage/side\n")
    print(f"{'Symbol':<10} {'Net %':>8} {'Win %':>7} {'PF':>6} {'Max DD %':>9} {'Trades':>7}")
    for sym, r in results.items():
        m = r["metrics"]
        pf = "—" if m["profit_factor"] is None else f"{m['profit_factor']:.2f}"
        print(f"{sym:<10} {m['net_return_pct']:>8.2f} {m['win_rate_pct']:>7.2f} {pf:>6} {m['max_drawdown_pct']:>9.2f} {m['total_trades']:>7}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Backtest the 9/21 EMA + 200 EMA crypto futures rules on Mudrex candles")
    ap.add_argument("--symbols", default=",".join(CryptoConfig().symbols))
    ap.add_argument("--timeframe", default=CryptoConfig().timeframe)
    ap.add_argument("--days", type=int, default=365)
    ap.add_argument("--leverage", type=int, default=CryptoConfig().leverage)
    ap.add_argument("--risk", type=float, default=CryptoConfig().risk_per_trade_pct)
    a = ap.parse_args()
    logging.basicConfig(level=logging.WARNING)
    cfg = CryptoConfig.from_dict({"symbols": a.symbols.split(","), "timeframe": a.timeframe, "leverage": a.leverage,
                                  "risk_per_trade_pct": a.risk})
    print(f"Fetching {cfg.timeframe} candles from Mudrex for {', '.join(cfg.symbols)} "
          f"(as of {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC)…")
    _print(run(cfg, a.days), cfg)


if __name__ == "__main__":
    main()
