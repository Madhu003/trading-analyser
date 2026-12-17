"""
9/21 EMA crossover strategy: live signal and backtest.

Rules
  • EMA(9) crosses above EMA(21) on a closed bar  -> bullish signal (buy / go long)
  • EMA(9) crosses below EMA(21) on a closed bar  -> bearish signal (exit long; go short in long_short mode)
  • The trade is filled at the NEXT bar's open (no look-ahead: the cross is only known once the bar closes)
  • Optional stop-loss / target in % of the entry price, checked on every bar's high/low
  • Intraday timeframes can square off at a fixed time (default 15:15 IST) and never hold overnight
  • Costs: brokerage + taxes (% per side) and slippage (% per side) are taken from every fill

The engine runs on the underlying (NIFTY 50 by default), so P&L is points moved x quantity. Quantity comes
from capital by default (sizing="capital": position_pct % of the current equity, so gains and losses
compound) or is fixed (sizing="fixed": `quantity` units every trade, like one futures lot). It's a proxy for the video's ATM option buying: an option moves less than the
index (delta ~0.5) and loses time value, so treat these numbers as an upper bound for option buyers.
"""
from __future__ import annotations

import logging
import time
from dataclasses import asdict, dataclass, fields
from datetime import date, datetime, timedelta
from threading import Lock
from typing import Any

import numpy as np
import pandas as pd

from .constants import IST, LOGGER_NAME, TRADING_DAYS_PER_YEAR, Upstox
from .settings import Settings

log = logging.getLogger(LOGGER_NAME)

# Upstox v3 history: candle unit/interval, and the longest range one call may ask for
TIMEFRAMES: dict[str, dict[str, Any]] = {
    "5m": {"unit": "minutes", "interval": 5, "chunk_days": 28, "label": "5 minutes", "intraday": True},
    "15m": {"unit": "minutes", "interval": 15, "chunk_days": 28, "label": "15 minutes", "intraday": True},
    "30m": {"unit": "minutes", "interval": 30, "chunk_days": 85, "label": "30 minutes", "intraday": True},
    "1h": {"unit": "hours", "interval": 1, "chunk_days": 85, "label": "1 hour", "intraday": True},
    "1d": {"unit": "days", "interval": 1, "chunk_days": 3000, "label": "1 day", "intraday": False},
}
INTRADAY_HISTORY_FROM = "2022-01-01"   # Upstox keeps minute/hour candles from January 2022

INDICES = [
    {"key": "NSE_INDEX|Nifty 50", "symbol": "NIFTY 50", "name": "NIFTY 50 index"},
    {"key": "NSE_INDEX|Nifty Bank", "symbol": "NIFTY BANK", "name": "NIFTY Bank index"},
    {"key": "NSE_INDEX|Nifty Fin Service", "symbol": "FINNIFTY", "name": "NIFTY Financial Services index"},
]


class Mode:
    LONG_SHORT = "long_short"   # always in the market: long after a bullish cross, short after a bearish one
    LONG_ONLY = "long_only"     # long after a bullish cross, flat after a bearish one


class ExitReason:
    CROSS = "Opposite crossover"
    STOP = "Stop-loss"
    TARGET = "Target"
    EOD = "End-of-day square-off"


@dataclass
class EmaSettings:
    instrument_key: str = "NSE_INDEX|Nifty 50"
    symbol: str = "NIFTY 50"
    timeframe: str = "15m"
    fast: int = 9
    slow: int = 21
    mode: str = Mode.LONG_SHORT
    capital: float = 200_000            # starting equity
    sizing: str = "capital"             # capital: size each trade from equity | fixed: `quantity` units every trade
    position_pct: float = 100.0         # sizing=capital: % of current equity per trade (100 = no leverage, 500 = 5x)
    lot_size: int = 1                   # sizing=capital: round the quantity down to whole lots (1 = any number of units)
    quantity: int = 75                  # sizing=fixed: units per trade (e.g. one NIFTY lot)
    stop_loss_pct: float = 1.0          # 0 = off. On by default: a stop keeps one bad trade small
    target_pct: float = 2.0             # 0 = off. 2:1 against the stop
    intraday_squareoff: bool = True     # intraday timeframes: close everything at squareoff_time
    squareoff_time: str = "15:15"
    cost_per_side_pct: float = 0.015    # brokerage + STT + exchange + stamp + GST, per buy or sell (~NIFTY futures)
    slippage_pct: float = 0.01          # per fill (~2-3 NIFTY points)
    backtest_start: str = ""            # "" = 1 year back
    backtest_end: str = ""              # "" = today

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "EmaSettings":
        names = {f.name: f for f in fields(cls)}
        values = {}
        for k, v in (raw or {}).items():
            if k in names and v is not None and v != "":
                values[k] = v
        s = cls(**values)
        s.validate()
        return s

    def validate(self) -> None:
        errs = []
        if self.timeframe not in TIMEFRAMES:
            errs.append(f"timeframe must be one of {', '.join(TIMEFRAMES)}")
        if not (1 <= int(self.fast) < int(self.slow) <= 400):
            errs.append("fast EMA must be smaller than slow EMA (and slow at most 400)")
        if self.mode not in (Mode.LONG_SHORT, Mode.LONG_ONLY):
            errs.append("mode must be long_short or long_only")
        if int(self.quantity) <= 0 or float(self.capital) <= 0:
            errs.append("quantity and capital must be positive")
        if self.sizing not in ("capital", "fixed"):
            errs.append("sizing must be capital or fixed")
        if not (1 <= float(self.position_pct) <= 1000):
            errs.append("position % must be between 1 and 1000")
        if int(self.lot_size) < 1:
            errs.append("lot size must be at least 1")
        for name in ("stop_loss_pct", "target_pct", "cost_per_side_pct", "slippage_pct"):
            if float(getattr(self, name)) < 0:
                errs.append(f"{name} can't be negative")
        try:
            h, m = (int(x) for x in str(self.squareoff_time).split(":"))
            assert 0 <= h < 24 and 0 <= m < 60
        except Exception:
            errs.append("squareoff_time must look like 15:15")
        for name in ("backtest_start", "backtest_end"):
            v = getattr(self, name)
            if v:
                try:
                    date.fromisoformat(v)
                except ValueError:
                    errs.append(f"{name} must be a date like 2024-01-01")
        if errs:
            raise ValueError("; ".join(errs))
        self.fast, self.slow, self.quantity, self.lot_size = int(self.fast), int(self.slow), int(self.quantity), int(self.lot_size)
        for name in ("capital", "position_pct", "stop_loss_pct", "target_pct", "cost_per_side_pct", "slippage_pct"):
            setattr(self, name, float(getattr(self, name)))
        self.intraday_squareoff = bool(self.intraday_squareoff)

    @property
    def tf(self) -> dict[str, Any]:
        return TIMEFRAMES[self.timeframe]

    @property
    def start(self) -> str:
        start = self.backtest_start or (date.today() - timedelta(days=365)).isoformat()
        if self.tf["intraday"]:
            start = max(start, INTRADAY_HISTORY_FROM)
        return start

    @property
    def end(self) -> str:
        return self.backtest_end or date.today().isoformat()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ─────────────────────────────────────────────────────────────── candles from Upstox
class CandleSource:
    """OHLC candles for one instrument and timeframe; history + today's intraday, cached in memory."""

    _cache: dict[tuple, tuple[float, pd.DataFrame]] = {}
    _lock = Lock()
    HISTORY_TTL = 6 * 3600      # completed days don't change
    TODAY_TTL = 30              # today's bars: re-ask Upstox at most every 30 s

    def __init__(self, settings: Settings):
        self.s = settings

    def _client(self):
        from .upstox import UpstoxClient

        return UpstoxClient(self.s).connect()

    @staticmethod
    def _frame(candles: list) -> pd.DataFrame:
        if not candles:
            return pd.DataFrame(columns=["Time", "Open", "High", "Low", "Close", "Volume"])
        df = pd.DataFrame(candles, columns=Upstox.CANDLE_COLUMNS).rename(columns={"Date": "Time"}).drop(columns=["OI"])
        df["Time"] = pd.to_datetime(df["Time"]).dt.tz_convert(IST).dt.tz_localize(None)   # IST wall-clock time
        return df

    def history(self, key: str, timeframe: str, start: str, end: str) -> pd.DataFrame:
        tf = TIMEFRAMES[timeframe]
        cache_key = ("h", key, timeframe, start, end)
        with self._lock:
            hit = self._cache.get(cache_key)
            if hit and time.time() - hit[0] < self.HISTORY_TTL:
                return hit[1]
        sdk, api = self._client()
        history = sdk.HistoryV3Api(api)
        frames = []
        chunk_end, first = date.fromisoformat(end), date.fromisoformat(start)
        while chunk_end >= first:
            chunk_start = max(first, chunk_end - timedelta(days=tf["chunk_days"]))
            resp = history.get_historical_candle_data1(key, tf["unit"], tf["interval"], chunk_end.isoformat(),
                                                       chunk_start.isoformat())
            candles = (resp.data.candles if resp and resp.data else None) or []
            if candles:
                frames.append(self._frame(candles))
            chunk_end = chunk_start - timedelta(days=1)
            time.sleep(Upstox.REQUEST_PAUSE_SECONDS)
        df = self._tidy(frames)
        with self._lock:
            self._cache[cache_key] = (time.time(), df)
        return df

    def today(self, key: str, timeframe: str) -> pd.DataFrame:
        """Today's candles so far (the last one may still be forming)."""
        tf = TIMEFRAMES[timeframe]
        cache_key = ("t", key, timeframe)
        with self._lock:
            hit = self._cache.get(cache_key)
            # a copy fetched BEFORE the latest candle boundary still holds that candle half-formed: never reuse it,
            # or a crossover on the candle that just closed is judged on a partial close and then never re-checked
            if hit and time.time() - hit[0] < self.TODAY_TTL and hit[0] >= self._boundary(tf):
                return hit[1]
        sdk, api = self._client()
        try:
            resp = sdk.HistoryV3Api(api).get_intra_day_candle_data(key, tf["unit"], tf["interval"])
            df = self._tidy([self._frame((resp.data.candles if resp and resp.data else None) or [])])
        except Exception as exc:   # market closed / holiday: no intraday data
            log.info("[EMA] no intraday candles for %s (%s)", key, exc.__class__.__name__)
            df = self._tidy([])
        with self._lock:
            self._cache[cache_key] = (time.time(), df)
        return df

    @staticmethod
    def _boundary(tf: dict) -> float:
        """Epoch time of the most recent candle boundary today (candles start at 09:15 IST); 0 when there is none."""
        if not tf.get("intraday"):
            return 0.0
        now = datetime.now(IST)
        step = tf["interval"] * (60 if tf["unit"] == "hours" else 1)
        open_ = now.replace(hour=9, minute=15, second=0, microsecond=0)
        if now < open_:
            return 0.0
        return (open_ + timedelta(minutes=step * int((now - open_).total_seconds() // (step * 60)))).timestamp()

    @staticmethod
    def _tidy(frames: list[pd.DataFrame]) -> pd.DataFrame:
        frames = [f for f in frames if not f.empty]
        if not frames:
            return pd.DataFrame(columns=["Time", "Open", "High", "Low", "Close", "Volume"])
        df = pd.concat(frames, ignore_index=True)
        df = df.drop_duplicates("Time").sort_values("Time").reset_index(drop=True)
        df[["Open", "High", "Low", "Close"]] = df[["Open", "High", "Low", "Close"]].astype(float)
        return df[(df[["Open", "High", "Low", "Close"]] > 0).all(axis=1)].reset_index(drop=True)

    def load(self, key: str, timeframe: str, start: str, end: str, include_today: bool = True) -> pd.DataFrame:
        df = self.history(key, timeframe, start, end)
        if include_today and end >= date.today().isoformat():
            df = self._tidy([df, self.today(key, timeframe)])
        return df


# ─────────────────────────────────────────────────────────────── indicators & signals
def add_emas(df: pd.DataFrame, fast: int, slow: int) -> pd.DataFrame:
    """EMA columns + cross: +1 bullish cross on this bar, -1 bearish cross, 0 none (warm-up bars never cross)."""
    df = df.copy()
    df["EmaFast"] = df["Close"].ewm(span=fast, adjust=False).mean()
    df["EmaSlow"] = df["Close"].ewm(span=slow, adjust=False).mean()
    above = (df["EmaFast"] > df["EmaSlow"]).astype(int)
    cross = above.diff().fillna(0).astype(int)
    cross.iloc[: slow * 2] = 0   # EMAs need ~2x the period before they're meaningful
    df["Cross"] = cross
    return df


def _ts(t: pd.Timestamp) -> str:
    """'2026-12-04T15:15' for intraday bars, '2026-12-04' for daily ones."""
    if not isinstance(t, pd.Timestamp):
        return str(t)
    return t.strftime("%Y-%m-%d") if (t.hour, t.minute) == (0, 0) else t.isoformat(timespec="minutes")


def chart_rows(df: pd.DataFrame, intraday: bool, last: int = 400) -> list[dict]:
    tail = df.tail(last)
    return [{"time": _ts(t) if intraday else t.strftime("%Y-%m-%d"), "open": o, "high": h, "low": lo, "close": c,
             "ema_fast": round(f, 2), "ema_slow": round(s, 2), "cross": int(x)}
            for t, o, h, lo, c, f, s, x in zip(tail["Time"], tail["Open"], tail["High"], tail["Low"], tail["Close"],
                                               tail["EmaFast"], tail["EmaSlow"], tail["Cross"])]


class EmaSignal:
    """Where the strategy stands right now: trend, the latest crossover, and what to do."""

    def __init__(self, s: EmaSettings):
        self.s = s

    def evaluate(self, df: pd.DataFrame, now: datetime | None = None) -> dict:
        s, tf = self.s, self.s.tf
        if len(df) < s.slow * 2 + 2:
            raise ValueError(f"Not enough candles ({len(df)}) to compute EMA({s.slow}) — pick a longer period")
        now = now or datetime.now(IST).replace(tzinfo=None)
        df = add_emas(df, s.fast, s.slow)
        # the last bar is still forming while its period hasn't ended: decide on closed bars only
        step = pd.Timedelta(minutes=tf["interval"] * (60 if tf["unit"] == "hours" else 1)) if tf["intraday"] \
            else pd.Timedelta(days=1)
        last_end = df["Time"].iloc[-1] + step if tf["intraday"] else df["Time"].iloc[-1] + pd.Timedelta(hours=15, minutes=30)
        forming = now < last_end
        closed = df.iloc[:-1] if forming else df
        bar = closed.iloc[-1]
        crosses = closed[closed["Cross"] != 0]
        last_cross = crosses.iloc[-1] if len(crosses) else None
        trend = "bullish" if bar["EmaFast"] > bar["EmaSlow"] else "bearish"
        fresh = bool(last_cross is not None and last_cross["Time"] == bar["Time"])
        if trend == "bullish":
            action = "BUY / go long" if fresh else "Hold long"
        else:
            action = ("SELL / go short" if s.mode == Mode.LONG_SHORT else "Exit long / stay flat") if fresh else \
                ("Hold short" if s.mode == Mode.LONG_SHORT else "Stay flat")
        return {
            "symbol": s.symbol, "instrument_key": s.instrument_key, "timeframe": s.timeframe,
            "checked_at": now.isoformat(timespec="seconds"),
            "bar_time": _ts(bar["Time"]), "last_price": float(df["Close"].iloc[-1]), "bar_close": float(bar["Close"]),
            "ema_fast": round(float(bar["EmaFast"]), 2), "ema_slow": round(float(bar["EmaSlow"]), 2),
            "gap_pct": round(float((bar["EmaFast"] / bar["EmaSlow"] - 1) * 100), 3),
            "trend": trend, "fresh_cross": fresh, "action": action, "forming_bar": bool(forming),
            "last_cross": None if last_cross is None else {
                "time": _ts(last_cross["Time"]), "direction": "bullish" if last_cross["Cross"] > 0 else "bearish",
                "close": float(last_cross["Close"]),
                "bars_ago": int(len(closed) - 1 - closed.index.get_loc(last_cross.name)),
            },
            "candles": chart_rows(df, tf["intraday"], last=300),
        }


# ─────────────────────────────────────────────────────────────── backtest
@dataclass
class _Trade:
    side: int            # +1 long, -1 short
    entry_i: int         # bar index of the fill
    entry_price: float   # after slippage
    signal_i: int        # bar index of the crossover
    qty: int             # units bought / sold short


class EmaBacktester:
    def __init__(self, s: EmaSettings):
        self.s = s

    def _fill(self, price: float, side: int, opening: bool) -> float:
        """Price after slippage: you pay up when buying, receive less when selling."""
        buying = (side > 0) == opening
        return price * (1 + self.s.slippage_pct / 100) if buying else price * (1 - self.s.slippage_pct / 100)

    def run(self, raw: pd.DataFrame) -> dict:
        s, tf = self.s, self.s.tf
        if len(raw) < s.slow * 2 + 5:
            raise ValueError(f"Only {len(raw)} candles in the period — not enough for EMA({s.slow}). Widen the dates.")
        df = add_emas(raw, s.fast, s.slow)
        df = df[df["Time"] >= pd.Timestamp(s.start)].reset_index(drop=True)
        if len(df) < 3:
            raise ValueError("No candles inside the backtest window")
        sq_h, sq_m = (int(x) for x in s.squareoff_time.split(":"))
        eod = tf["intraday"] and s.intraday_squareoff
        cost = s.cost_per_side_pct / 100
        skipped = 0                            # entries skipped: equity too small for one unit / lot

        def size(price: float) -> int:
            if s.sizing == "fixed":
                return s.quantity
            equity = s.capital + realised
            units = int(equity * s.position_pct / 100 // price)
            return (units // s.lot_size) * s.lot_size

        trades: list[dict] = []
        pos: _Trade | None = None
        realised = 0.0
        pending, pending_i = 0, -1             # crossover to act on at the next bar's open: +1 / -1
        equity_rows = []
        times = pd.to_datetime(df["Time"].to_numpy())
        opens, highs, lows, closes, crosses = (df[c].to_numpy() for c in ("Open", "High", "Low", "Close", "Cross"))

        def close(i, price_raw, reason):
            nonlocal pos, realised
            exit_px = self._fill(price_raw, pos.side, opening=False)
            qty = pos.qty
            gross = (exit_px - pos.entry_price) * pos.side * qty
            charges = (pos.entry_price + exit_px) * qty * cost
            net = gross - charges
            realised += net
            trades.append({
                "side": "LONG" if pos.side > 0 else "SHORT", "signal_time": _ts(times[pos.signal_i]),
                "entry_time": _ts(times[pos.entry_i]), "entry_price": round(pos.entry_price, 2),
                "exit_time": _ts(times[i]), "exit_price": round(exit_px, 2), "qty": qty,
                "points": round((exit_px - pos.entry_price) * pos.side, 2), "gross_pnl": round(gross, 2),
                "charges": round(charges, 2), "net_pnl": round(net, 2),
                "return_pct": round((exit_px / pos.entry_price - 1) * 100 * pos.side, 3), "exit_reason": reason,
                "bars": int(i - pos.entry_i),
            })
            pos = None

        for i in range(len(df)):
            t = times[i]
            o, h, lo, c = float(opens[i]), float(highs[i]), float(lows[i]), float(closes[i])
            late = eod and self._past(t, sq_h, sq_m)          # at/after the square-off time: no new trades
            if eod and i > 0 and t.date() != times[i - 1].date():
                pending = 0                                     # intraday signals don't carry overnight

            # 1. square-off time reached: close at this bar's open
            if pos and late:
                close(i, o, ExitReason.EOD)

            # 2. act on the previous bar's crossover at this bar's open
            if pending:
                if pos and pos.side != pending:
                    close(i, o, ExitReason.CROSS)
                if not pos and not late and (pending > 0 or s.mode == Mode.LONG_SHORT):
                    fill = self._fill(o, pending, opening=True)
                    q = size(fill)
                    if q >= 1:
                        pos = _Trade(pending, i, fill, pending_i, q)
                    else:
                        skipped += 1
                pending = 0

            # 3. stop-loss / target inside this bar (stop first when both are touched)
            if pos:
                stop = pos.entry_price * (1 - pos.side * s.stop_loss_pct / 100) if s.stop_loss_pct else None
                tgt = pos.entry_price * (1 + pos.side * s.target_pct / 100) if s.target_pct else None
                if stop is not None and ((pos.side > 0 and lo <= stop) or (pos.side < 0 and h >= stop)):
                    close(i, min(o, stop) if pos.side > 0 else max(o, stop), ExitReason.STOP)
                elif tgt is not None and ((pos.side > 0 and h >= tgt) or (pos.side < 0 and lo <= tgt)):
                    close(i, max(o, tgt) if pos.side > 0 else min(o, tgt), ExitReason.TARGET)

            # 4. day's last bar before the square-off time (e.g. a short session): close at its close
            if pos and eod and i < len(df) - 1 and times[i + 1].date() != t.date():
                close(i, c, ExitReason.EOD)

            # 5. a crossover on this bar's close is acted on at the next bar's open
            if crosses[i] != 0 and not late:
                pending, pending_i = int(np.sign(crosses[i])), i

            unreal = ((c - pos.entry_price) * pos.side * pos.qty) if pos else 0.0
            equity_rows.append((t, s.capital + realised + unreal, 1 if pos else 0, (pos.entry_price * pos.qty) if pos else 0.0))

        open_trade = None
        if pos:
            last_c = float(closes[-1])
            open_trade = {"side": "LONG" if pos.side > 0 else "SHORT", "entry_time": _ts(times[pos.entry_i]),
                          "entry_price": round(pos.entry_price, 2), "last_price": last_c,
                          "qty": pos.qty, "unrealised_pnl": round((last_c - pos.entry_price) * pos.side * pos.qty, 2)}
        return self._results(df, trades, open_trade, equity_rows, skipped)

    @staticmethod
    def _past(t: pd.Timestamp, h: int, m: int) -> bool:
        return (t.hour, t.minute) >= (h, m)

    def _results(self, df, trades, open_trade, equity_rows, skipped: int = 0) -> dict:
        s = self.s
        eq = pd.DataFrame(equity_rows, columns=["Time", "Equity", "Open", "Exposure"])
        daily = eq.groupby(eq["Time"].dt.date).agg(Equity=("Equity", "last"), Open=("Open", "max"),
                                                    Exposure=("Exposure", "max"))
        bench_close = df.groupby(df["Time"].dt.date)["Close"].last()
        first_close = float(df["Close"].iloc[0])
        if s.sizing == "fixed":
            bench = s.capital + (bench_close - first_close) * s.quantity          # buy & hold the same quantity
        else:
            bench = s.capital * bench_close / first_close * min(1.0, s.position_pct / 100) \
                + s.capital * max(0.0, 1 - s.position_pct / 100)               # buy & hold the same % of capital
        peak = daily["Equity"].cummax()
        dd = (daily["Equity"] / peak - 1) * 100
        bpeak = bench.cummax()
        bdd = (bench / bpeak - 1) * 100
        curve = [{"date": d.isoformat(), "equity": round(float(e), 2), "benchmark": round(float(b), 2),
                  "drawdown_pct": round(float(x), 2), "benchmark_drawdown_pct": round(float(y), 2),
                  "open_positions": int(op), "invested_pct": round(float(ex) / s.capital * 100, 1)}
                 for d, e, b, x, y, op, ex in zip(daily.index, daily["Equity"], bench.reindex(daily.index),
                                                  dd, bdd.reindex(daily.index), daily["Open"], daily["Exposure"])]

        t = pd.DataFrame(trades)
        n = len(t)
        wins = t[t["net_pnl"] > 0] if n else t
        losses = t[t["net_pnl"] <= 0] if n else t
        net = float(t["net_pnl"].sum()) if n else 0.0
        gross_win = float(wins["net_pnl"].sum()) if n else 0.0
        gross_loss = -float(losses["net_pnl"].sum()) if n else 0.0
        final = float(daily["Equity"].iloc[-1])
        days = max(1, (daily.index[-1] - daily.index[0]).days)
        rets = daily["Equity"].pct_change().dropna()
        sharpe = float(rets.mean() / rets.std() * np.sqrt(TRADING_DAYS_PER_YEAR)) if len(rets) > 2 and rets.std() > 0 else None

        def side_stats(side):
            x = t[t["side"] == side] if n else t
            return {"trades": int(len(x)), "net_pnl": round(float(x["net_pnl"].sum()), 2) if len(x) else 0.0,
                    "win_rate_pct": round(float((x["net_pnl"] > 0).mean() * 100), 1) if len(x) else None}

        streak = 0
        worst = 0
        for v in (t["net_pnl"] if n else []):
            streak = streak + 1 if v <= 0 else 0
            worst = max(worst, streak)

        summary = {
            "trades": n, "wins": int(len(wins)), "losses": int(len(losses)),
            "win_rate_pct": round(len(wins) / n * 100, 1) if n else None,
            "net_pnl": round(net, 2), "gross_pnl": round(float(t["gross_pnl"].sum()), 2) if n else 0.0,
            "charges": round(float(t["charges"].sum()), 2) if n else 0.0,
            "return_pct": round((final / s.capital - 1) * 100, 2),
            "cagr_pct": round(((final / s.capital) ** (365 / days) - 1) * 100, 2) if final > 0 and days >= 30 else None,
            "max_drawdown_pct": round(float(dd.min()), 2), "benchmark_max_drawdown_pct": round(float(bdd.min()), 2),
            "benchmark_return_pct": round(float((bench.iloc[-1] / s.capital - 1) * 100), 2),
            "profit_factor": round(gross_win / gross_loss, 2) if gross_loss > 0 else None,
            "avg_win": round(float(wins["net_pnl"].mean()), 2) if len(wins) else None,
            "avg_loss": round(float(losses["net_pnl"].mean()), 2) if len(losses) else None,
            "expectancy": round(net / n, 2) if n else None,
            "largest_win": round(float(t["net_pnl"].max()), 2) if n else None,
            "largest_loss": round(float(t["net_pnl"].min()), 2) if n else None,
            "max_losing_streak": worst, "sharpe": round(sharpe, 2) if sharpe is not None else None,
            "avg_points": round(float(t["points"].mean()), 2) if n else None,
            "long": side_stats("LONG"), "short": side_stats("SHORT"),
            "exit_reasons": t["exit_reason"].value_counts().to_dict() if n else {},
            "first_bar": _ts(df["Time"].iloc[0]), "last_bar": _ts(df["Time"].iloc[-1]), "bars": int(len(df)),
            "final_equity": round(final, 2),
            "skipped_entries": skipped, "avg_qty": round(float(t["qty"].mean()), 1) if n else None,
        }
        return {"settings": s.to_dict(), "summary": summary, "trades": trades, "open_trade": open_trade,
                "equity_curve": curve, "candles": chart_rows(df, s.tf["intraday"], last=600),
                "run_at": datetime.now(IST).isoformat(timespec="seconds")}
