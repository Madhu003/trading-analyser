"""
Chronological portfolio backtest — one shared pot of cash, walked day by day.

Mirrors how the system is traded by hand with GTT orders:
  every trading day:
    1. open:     a gap through the stop / target fills at the open
    2. open:     (daily timeframe only) yesterday's signals are bought
    3. intraday: stop-loss / target touched by the day's Low / High (GTT triggers)
    4. (trail_mode=pct) the stop moves up to the highest High since entry - TRAIL_PCT %
  on each strategy bar's close (Friday ~3 PM for weekly):
    5. trail_mode=low: trailing stops move up to the lowest Low of the last TRAIL_BARS bars
       trail_mode=ema: a close below the TRAIL_EMA_DAYS-day EMA sells at that close
    6. new 52-week-high stocks that pass the filters are bought (weekly: at Friday's close)
       if cash & slots allow — and, with MARKET_FILTER on, only while the market is above its EMA

TARGET_ACTION=exit  -> sell at the target ("TGT Hit")         (default, like a GTT OCO)
TARGET_ACTION=hold  -> keep holding past the target; only the trailing stop exits
Costs (COST_PER_SIDE_PCT) are charged on every buy and sell.
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from typing import NamedTuple

import pandas as pd

from .constants import GAP_SUFFIX, WEEK_PERIOD, ExitReason, SameBarRule, TargetAction, Timeframe, TradeStatus, TrailMode
from .analytics import PerformanceAnalyzer, StatisticsReport, TradeLedger, TrustEvaluator
from .settings import Settings
from .strategy import PositionSizer


class Bar(NamedTuple):
    """What the backtest needs from one strategy bar of one stock."""

    signal: int
    strength: float
    trail_low: float
    atr: float
    trail_ema: float


@dataclass
class Position:
    """One open trade."""

    symbol: str
    entry_date: pd.Timestamp
    entry_bar: int
    entry_price: float
    qty: int
    cost: float            # cash paid incl. buy charges
    initial_sl: float
    tsl: float | None
    stop: float            # effective stop = max(initial SL, trailing SL)
    target: float
    target_hit: bool = False
    peak: float = 0.0          # highest High since entry (for the % trailing stop)
    time_checked: bool = False

    def raise_trailing_stop(self, trail_low: float) -> None:
        """Trailing stops only move up."""
        self.tsl = max(self.tsl or 0, trail_low)
        self.stop = max(self.stop, self.tsl)

    def stop_reason(self) -> str:
        hit_trailing = self.tsl is not None and self.tsl >= self.initial_sl and self.stop == self.tsl
        return ExitReason.TSL_HIT if hit_trailing else ExitReason.SL_HIT

    def to_row(self, when: pd.Timestamp, price: float, pnl: float, reason: str, bars: int) -> dict:
        invested = self.qty * self.entry_price
        gross = self.qty * (price - self.entry_price)
        return {
            "symbol": self.symbol,
            "entry_date": self.entry_date.date().isoformat(),
            "exit_date": when.date().isoformat(),
            "entry_price": round(self.entry_price, 2),
            "exit_price": round(price, 2),
            "qty": self.qty,
            "initial_sl": round(self.initial_sl, 2),
            "tsl": round(self.tsl, 2) if self.tsl is not None else None,
            "stop_loss": round(self.stop, 2),
            "target": round(self.target, 2),
            "invested": round(invested, 2),
            "charges": round(gross - pnl, 2),
            "pnl": round(pnl, 2),
            "pnl_pct": round(pnl / invested * 100, 2),
            "hold_days": (when - self.entry_date).days,
            "bars_held": bars,
            "exit_reason": reason,
            "status": TradeStatus.CLOSED,
        }


class Portfolio:
    """Cash, open positions, closed trades and the counters the backtest reports."""

    def __init__(self, settings: Settings):
        self.s = settings
        self.sizer = PositionSizer(settings)
        self.cost_rate = settings.cost_per_side_pct / 100
        self.cash = float(settings.capital)
        self.positions: dict[str, Position] = {}
        self.last_close: dict[str, float] = {}
        self.trades: list[dict] = []
        self.skipped_no_slot = 0
        self.skipped_no_cash = 0

    def equity(self) -> float:
        return self.cash + sum(p.qty * self.last_close.get(x, p.entry_price) for x, p in self.positions.items())

    def invested_value(self) -> float:
        return sum(p.qty * self.last_close[sym] for sym, p in self.positions.items())

    def initial_stop(self, price: float, b: Bar) -> float:
        s = self.s
        if s.atr_stop_mult > 0 and b.atr == b.atr and b.atr > 0:
            return max(price - s.atr_stop_mult * b.atr, price * 0.01)
        return price * (1 - s.stop_loss_pct / 100)

    def buy(self, sym: str, price: float, when: pd.Timestamp, bar: int, b: Bar, equity: float) -> None:
        if len(self.positions) >= self.s.max_open_positions:
            self.skipped_no_slot += 1
            return
        c = self.cost_rate
        sl = self.initial_stop(price, b)
        qty = min(self.sizer.size(price, equity, sl)["qty"], math.floor(self.cash / (price * (1 + c))))
        if qty <= 0:
            self.skipped_no_cash += 1
            return
        cost = qty * price * (1 + c)
        self.cash -= cost
        tl = b.trail_low
        tsl = tl if self.s.trail_mode == TrailMode.LOW and self.s.trail_bars > 0 and tl == tl and tl < price else None
        self.positions[sym] = Position(sym, when, bar, price, qty, cost, sl, tsl, max(sl, tsl or 0),
                                       price * (1 + self.s.target_pct / 100), peak=price)

    def sell(self, sym: str, price: float, when: pd.Timestamp, reason: str, bar: int) -> None:
        p = self.positions.pop(sym)
        proceeds = p.qty * price * (1 - self.cost_rate)
        self.cash += proceeds
        self.trades.append(p.to_row(when, price, proceeds - p.cost, reason, bar - p.entry_bar))

    def mark(self, day: dict[str, tuple]) -> None:
        for sym, (_, _, _, cl) in day.items():
            self.last_close[sym] = cl

    def snapshot(self, when: pd.Timestamp) -> dict:
        invested = self.invested_value()
        return {"date": when, "equity": self.cash + invested, "cash": self.cash,
                "invested_pct": invested / (self.cash + invested) * 100, "open_positions": len(self.positions)}


class Backtester:
    """Runs the strategy over history and returns every table the UI / report needs."""

    def __init__(self, settings: Settings):
        self.s = settings
        self.weekly = settings.timeframe == Timeframe.WEEKLY
        self.hold_after_target = settings.target_action == TargetAction.HOLD
        self.trail = settings.trail_mode
        self.ledger = TradeLedger(settings)
        self.analyzer = PerformanceAnalyzer(settings)

    # ------------------------------------------------------------ public
    def run(self, daily: pd.DataFrame, tf: pd.DataFrame, live_prices: dict[str, float] | None = None,
            market: pd.Series | None = None) -> dict:
        """
        market: per-day True/False "new buys allowed" (the market filter); None = always allowed.
        daily : daily OHLC (exits are checked on these, like GTT orders that trigger any day)
        tf    : strategy-timeframe bars with indicators (weekly by default) — decisions happen
                on each bar's last trading day: new buys, and moving trailing stops up.
        """
        start, end = pd.Timestamp(self.s.backtest_start), pd.Timestamp(self.s.end_date)
        window = daily[(daily["Date"] >= start) & (daily["Date"] <= end)]
        if window.empty:
            raise ValueError("No price data inside the backtest window")
        bars, decide = self._index(window, tf, start, end)

        pf = Portfolio(self.s)
        pending: dict[str, tuple] = {}  # daily mode: buy at next open
        curve = []
        signals_total = 0
        blocked_days = 0
        dates = sorted(bars)
        bar = 0
        for i, d in enumerate(dates):
            bar = d.to_period(WEEK_PERIOD).ordinal if self.weekly else i  # bars held counts strategy bars
            day = bars[d]
            self._gaps_at_open(pf, day, d, bar)
            if pending:
                self._buy_pending(pf, pending, day, d, bar)
            self._intraday_exits(pf, day, d, bar)
            self._update_peaks(pf, day)
            pf.mark(day)
            if d in decide:
                buys_ok = market is None or bool(market.get(d, True))
                if not buys_ok:
                    blocked_days += 1
                signals_total += self._decide(pf, pending, decide[d], day, d, bar, buys_ok)
            curve.append(pf.snapshot(d))
        out = self._results(pf, window, curve, dates[-1], bar, signals_total, live_prices)
        out["summary"]["market_blocked_bars"] = blocked_days
        return out

    # ------------------------------------------------------------ daily steps
    @staticmethod
    def _index(window: pd.DataFrame, tf: pd.DataFrame, start, end):
        bars: dict[pd.Timestamp, dict[str, tuple]] = defaultdict(dict)
        for r in window.itertuples(index=False):
            bars[r.Date][r.Symbol] = (r.Open, r.High, r.Low, r.Close)
        decide: dict[pd.Timestamp, dict[str, Bar]] = defaultdict(dict)
        nan = float("nan")
        for r in tf[(tf["Date"] >= start) & (tf["Date"] <= end)].itertuples(index=False):
            strength = (r.Close / r.Prior52WHigh - 1) if r.Prior52WHigh == r.Prior52WHigh else 0.0
            decide[r.Date][r.Symbol] = Bar(int(r.Signal), strength, r.TrailLow,
                                           getattr(r, "ATR", nan), getattr(r, "TrailEMA", nan))
        return bars, decide

    def _gaps_at_open(self, pf: Portfolio, day, d, bar):
        """A gap through the stop / target fills at the open."""
        for sym in list(pf.positions):
            if sym not in day:
                continue
            o, p = day[sym][0], pf.positions[sym]
            if o <= p.stop:
                pf.sell(sym, o, d, p.stop_reason() + GAP_SUFFIX, bar)
            elif o >= p.target and not p.target_hit:
                if self.hold_after_target:
                    p.target_hit = True
                else:
                    pf.sell(sym, o, d, ExitReason.TGT_HIT + GAP_SUFFIX, bar)

    @staticmethod
    def _buy_pending(pf: Portfolio, pending, day, d, bar):
        """Daily mode: yesterday's signals are bought at today's open."""
        eq = pf.equity()
        for sym in sorted((x for x in pending if x in day), key=lambda x: -pending[x].strength):
            b = pending.pop(sym)
            if sym not in pf.positions:
                pf.buy(sym, day[sym][0], d, bar, b, eq)

    def _intraday_exits(self, pf: Portfolio, day, d, bar):
        """Stop / target touched during the day (GTT triggers), then the optional time stop."""
        for sym in list(pf.positions):
            if sym not in day:
                continue
            _, h, l, cl = day[sym]
            p = pf.positions[sym]
            hit_sl, hit_tg = l <= p.stop, (h >= p.target) and not p.target_hit
            if hit_sl and (not hit_tg or self.s.same_bar_rule == SameBarRule.STOP_FIRST):
                pf.sell(sym, p.stop, d, p.stop_reason(), bar)
            elif hit_tg:
                if self.hold_after_target:
                    p.target_hit = True
                else:
                    pf.sell(sym, p.target, d, ExitReason.TGT_HIT, bar)
            elif self.s.time_stop_days and not p.time_checked and (d - p.entry_date).days >= self.s.time_stop_days:
                p.time_checked = True   # checked once: sell a laggard, keep a winner
                floor = self.s.time_stop_min_gain_pct
                if floor is None or (cl / p.entry_price - 1) * 100 < floor:
                    pf.sell(sym, cl, d, ExitReason.TIME_STOP, bar)

    def _update_peaks(self, pf: Portfolio, day):
        """Track each position's highest High; trail_mode=pct raises the stop to peak - TRAIL_PCT %."""
        for sym, p in pf.positions.items():
            if sym in day:
                p.peak = max(p.peak, day[sym][1])
                if self.trail == TrailMode.PCT:
                    p.raise_trailing_stop(p.peak * (1 - self.s.trail_pct / 100))

    def _decide(self, pf: Portfolio, pending, dec, day, d, bar, buys_ok: bool = True) -> int:
        """Bar close (Friday for weekly): trailing exits / stops, then buy new 52-week highs."""
        for sym in list(pf.positions):
            if sym not in dec:
                continue
            p, b = pf.positions[sym], dec[sym]
            if self.trail == TrailMode.LOW and self.s.trail_bars > 0 and b.trail_low == b.trail_low:
                p.raise_trailing_stop(b.trail_low)
            elif self.trail == TrailMode.EMA and sym in day and b.trail_ema == b.trail_ema and day[sym][3] < b.trail_ema:
                pf.sell(sym, day[sym][3], d, ExitReason.EMA_EXIT, bar)
        fresh = [(sym, v) for sym, v in dec.items() if v.signal == 1 and sym in day]
        if not buys_ok:
            return len(fresh)
        eq = pf.equity()
        for sym, b in sorted(fresh, key=lambda kv: -kv[1].strength):
            if sym in pf.positions:
                continue
            if self.weekly:
                pf.buy(sym, day[sym][3], d, bar, b, eq)   # buy Friday ~3 PM ≈ close
            else:
                pending[sym] = b
        return len(fresh)

    # ------------------------------------------------------------ results
    def _results(self, pf: Portfolio, window, curve, last_day, bar, signals_total, live_prices) -> dict:
        # current market price: live Upstox LTP if we have it, else last close
        cmp = {**pf.last_close, **{k: v for k, v in (live_prices or {}).items() if k in pf.last_close}}
        c = pf.cost_rate
        open_pos = []
        for sym, p in pf.positions.items():
            px = cmp[sym]
            value = p.qty * px * (1 - c)
            reason = ExitReason.TGT_HIT if p.target_hit else ExitReason.OPEN
            row = p.to_row(last_day, px, value - p.cost, reason, bar - p.entry_bar)
            row.update(exit_date=None, status=TradeStatus.OPEN, unrealized_pnl=row["pnl"], unrealized_pct=row["pnl_pct"])
            open_pos.append(row)

        trades_df, open_df, curve_df = pd.DataFrame(pf.trades), pd.DataFrame(open_pos), pd.DataFrame(curve)
        if live_prices and pf.positions:  # reflect live prices in today's equity point
            curve_df.loc[curve_df.index[-1], "equity"] = pf.cash + sum(p.qty * cmp[x] for x, p in pf.positions.items())
        curve_df = self.analyzer.with_benchmark(curve_df, window)

        ledger = self.ledger.build(trades_df, open_df, cmp)
        summary = self.analyzer.metrics(trades_df, open_df, curve_df)
        summary.update({"signals_total": signals_total, "skipped_no_slot": pf.skipped_no_slot,
                        "skipped_no_cash": pf.skipped_no_cash})
        return {
            "summary": summary,
            "portfolio": self.ledger.summary(ledger, pf.cash),
            "ledger": ledger,
            "trades": trades_df,
            "open_positions": open_df,
            "equity_curve": curve_df,
            "yearly": self.analyzer.yearly(curve_df),
            "exit_breakdown": self.analyzer.exit_breakdown(ledger),
            "per_symbol": self.analyzer.per_symbol(trades_df),
            "trust": TrustEvaluator(self.s).evaluate(summary),
            "report": StatisticsReport(self.s).build(ledger, curve_df),
            "monthly": self.analyzer.monthly(curve_df),
        }
