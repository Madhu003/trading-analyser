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

Optional extra rules (off by default):
  Market    : no new buys while NIFTY 50 is below its 200-day EMA     MARKET_FILTER, MARKET_EMA_DAYS
  Volume    : breakout bar's volume >= 1.5x the prior 20 bars' avg     MIN_VOLUME_RATIO, VOLUME_AVG_BARS
  Trend     : stage-2 uptrend, SMA50 > SMA150 > SMA200                TREND_FILTER
  Liquidity : price and median daily turnover floors                  MIN_PRICE, MIN_TURNOVER_CR

Sizing (SIZING_MODE):
  fixed_amount : qty = floor(CAPITAL_PER_STOCK / price)          e.g. 5000 / 528.65 = 9
  risk_pct     : qty = floor(equity * RISK% / (price * STOP_LOSS%)), capped at MAX_POSITION_PCT
"""
from __future__ import annotations

import math

import pandas as pd

from .constants import (
    DAILY_52W_BARS, WEEK_PERIOD, HitOn, Limits, MarketFilter, PriceOrigin, SignalPrice, SizingMode, Timeframe, TrailMode,
)
from .settings import Settings


class PositionSizer:
    """Quantity, stop and target for a buy at `price` given current equity."""

    def __init__(self, settings: Settings):
        self.s = settings

    def size(self, price: float, equity: float, stop: float | None = None) -> dict:
        """`stop` overrides the percentage stop (e.g. an ATR stop)."""
        if stop is None or not 0 < stop < price:
            stop = price * (1 - self.s.stop_loss_pct / 100)
        target = price * (1 + self.s.target_pct / 100)
        risk_per_share = price - stop
        risk_budget = equity * self.s.risk_per_trade_pct / 100
        if self.s.sizing_mode == SizingMode.FIXED_AMOUNT:
            qty = math.floor(self.s.capital_per_stock / price)
        else:
            qty = math.floor(risk_budget / risk_per_share) if risk_per_share > 0 else 0
            qty = min(qty, math.floor(equity * self.s.max_position_pct / 100 / price))
        qty = max(qty, 0)
        return {
            "qty": qty,
            "stop": round(stop, 2),
            "target": round(target, 2),
            "investment": round(qty * price, 2),
            "max_loss": round(qty * (stop - price), 2),
            "potential_gain": round(qty * (target - price), 2),
            "capped": self.s.sizing_mode == SizingMode.RISK_PCT and qty > 0 and qty * risk_per_share < risk_budget * 0.999,
        }




class BreakoutStrategy:
    """52-week-high breakout: bars on the strategy timeframe, indicators, and today's scan."""

    DAILY_52W_BARS = DAILY_52W_BARS

    def __init__(self, settings: Settings):
        self.s = settings
        self.sizer = PositionSizer(settings)

    def to_timeframe(self, daily: pd.DataFrame) -> pd.DataFrame:
        """Daily OHLCV -> weekly bars (Mon–Fri). Each bar is dated on its last trading day."""
        if self.s.timeframe == Timeframe.DAILY:
            return daily.sort_values(["Symbol", "Date"]).copy()
        d = daily.sort_values(["Symbol", "Date"]).copy()
        d["_wk"] = d["Date"].dt.to_period(WEEK_PERIOD)
        w = d.groupby(["Symbol", "_wk"], sort=True).agg(
            Date=("Date", "last"), Open=("Open", "first"), High=("High", "max"),
            Low=("Low", "min"), Close=("Close", "last"), Volume=("Volume", "sum"),
        ).reset_index().drop(columns="_wk")
        return w



    def daily_indicators(self, daily: pd.DataFrame) -> pd.DataFrame:
        """Per stock and day: ATR(14), the trailing EMA, median turnover (₹ crore) and the stage-2 trend flag."""
        d = daily.sort_values(["Symbol", "Date"])[["Symbol", "Date", "High", "Low", "Close", "Volume"]].copy()
        by = d["Symbol"]
        close = d.groupby(by)["Close"]
        sma = {n: close.transform(lambda x, n=n: x.rolling(n, min_periods=n).mean()) for n in Limits.TREND_SMAS}
        a, b, c = Limits.TREND_SMAS
        prev = close.shift(1)
        tr = pd.concat([d["High"] - d["Low"], (d["High"] - prev).abs(), (d["Low"] - prev).abs()], axis=1).max(axis=1)
        n_atr, n_ema, n_to = Limits.ATR_DAYS, self.s.trail_ema_days, Limits.TURNOVER_DAYS
        d["ATR"] = tr.groupby(by).transform(lambda x: x.rolling(n_atr, min_periods=n_atr).mean())
        d["TrailEMA"] = close.transform(lambda x: x.ewm(span=n_ema, adjust=False, min_periods=n_ema).mean())
        d["Turnover"] = (d["Close"] * d["Volume"].fillna(0)).groupby(by).transform(
            lambda x: x.rolling(n_to, min_periods=5).median()) / 1e7
        d["Uptrend"] = ((sma[a] > sma[b]) & (sma[b] > sma[c])).astype(int)
        return d[["Symbol", "Date", "ATR", "TrailEMA", "Turnover", "Uptrend"]]

    def indicators(self, bars: pd.DataFrame, daily: pd.DataFrame | None = None) -> pd.DataFrame:
        """Signals on the strategy timeframe (weekly by default). `daily` adds the daily-based filters / exits."""
        s = self.s
        df = bars.sort_values(["Symbol", "Date"]).copy()
        g = df.groupby("Symbol", group_keys=False)
        n = s.lookback_bars
        df["Prior52WHigh"] = g["High"].transform(lambda x: x.shift(1).rolling(n, min_periods=n).max())
        df["Low52W"] = g["Low"].transform(lambda x: x.rolling(n, min_periods=n).min())
        probe = df["High"] if s.signal_price == SignalPrice.HIGH else df["Close"]
        breakout = probe >= df["Prior52WHigh"] * (1 - s.near_high_tolerance_pct / 100)
        vb = s.volume_avg_bars
        if "Volume" in df:
            avg = g["Volume"].transform(lambda x: x.shift(1).rolling(vb, min_periods=vb).mean())
            df["VolRatio"] = (df["Volume"] / avg).where(avg > 0)
        else:
            df["VolRatio"] = float("nan")
        if daily is not None and not daily.empty:
            df = df.merge(self.daily_indicators(daily), on=["Symbol", "Date"], how="left")
        else:
            for col in ("ATR", "TrailEMA", "Turnover", "Uptrend"):
                df[col] = float("nan")
        df["BreakoutOnly"] = breakout.values.astype(int)
        df["Signal"] = (breakout.values & self.passes_filters(df).values).astype(int)
        df["InZone"] = df["Signal"]
        g = df.groupby("Symbol", group_keys=False)
        prev = g["Signal"].shift(1).fillna(0).astype(int)
        run_id = (df["Signal"] != prev).cumsum()
        df["DaysInZone"] = df.groupby(["Symbol", run_id]).cumcount().add(1).where(df["Signal"] == 1, 0)
        df["Fresh"] = ((df["Signal"] == 1) & (prev == 0)).astype(int)
        if s.trail_bars > 0:
            df["TrailLow"] = g["Low"].transform(lambda x: x.rolling(s.trail_bars, min_periods=1).min())
        else:
            df["TrailLow"] = float("nan")
        return df

    def passes_filters(self, df: pd.DataFrame) -> pd.Series:
        """Volume, trend and liquidity rules (each on only when set). Missing data fails an active rule."""
        s = self.s
        ok = pd.Series(True, index=df.index)
        if s.min_volume_ratio > 0:
            ok &= df["VolRatio"].fillna(0) >= s.min_volume_ratio
        if s.trend_filter:
            ok &= df["Uptrend"].fillna(0) == 1
        if s.min_price > 0:
            ok &= df["Close"] >= s.min_price
        if s.min_turnover_cr > 0:
            ok &= df["Turnover"].fillna(0) >= s.min_turnover_cr
        return ok

    def filter_notes(self, row) -> list[str]:
        """Why a breakout failed the extra rules (empty = passes)."""
        s, out = self.s, []
        vr, up, to = row.get("VolRatio"), row.get("Uptrend"), row.get("Turnover")
        if s.min_volume_ratio > 0 and not (vr == vr and vr is not None and vr >= s.min_volume_ratio):
            out.append(f"volume {vr:.1f}x < {s.min_volume_ratio}x" if vr == vr and vr is not None else "no volume data")
        if s.trend_filter and up != 1:
            out.append("not in a stage-2 uptrend")
        if s.min_price > 0 and row.get("Close", 0) < s.min_price:
            out.append(f"price below ₹{s.min_price:g}")
        if s.min_turnover_cr > 0 and not (to == to and to is not None and to >= s.min_turnover_cr):
            out.append(f"turnover below ₹{s.min_turnover_cr:g} Cr")
        return out

    def market_regime(self, daily: pd.DataFrame, index: pd.DataFrame | None = None) -> tuple[pd.Series | None, dict]:
        """
        (per-day "new buys allowed" flags, today's state). NIFTY 50 needs `index` (Upstox daily candles);
        without it the equal-weight index of the scanned stocks stands in, and the state says so.
        """
        s = self.s
        if s.market_filter == MarketFilter.OFF:
            return None, {"filter": MarketFilter.OFF}
        used = s.market_filter
        if used == MarketFilter.NIFTY50 and index is not None and not index.empty:
            close = index.sort_values("Date").set_index("Date")["Close"].astype(float)
            label = "NIFTY 50"
        else:
            used = MarketFilter.UNIVERSE
            px = daily.pivot_table(index="Date", columns="Symbol", values="Close").sort_index()
            close = (1 + px.pct_change(fill_method=None).mean(axis=1).fillna(0)).cumprod() * 100
            label = "Equal-weight index of the stocks"
        n = s.market_ema_days
        ema = close.ewm(span=n, adjust=False, min_periods=n).mean()
        allowed = (close > ema) | ema.isna()
        last = close.index[-1]
        state = {"filter": s.market_filter, "used": used, "index": label, "ema_days": n,
                 "date": last.date().isoformat(), "close": round(float(close.iloc[-1]), 2),
                 "ema": round(float(ema.iloc[-1]), 2) if ema.iloc[-1] == ema.iloc[-1] else None,
                 "buys_allowed": bool(allowed.iloc[-1]),
                 "days_blocked_pct": round(float((~allowed).mean() * 100), 1)}
        if s.market_filter == MarketFilter.NIFTY50 and used != MarketFilter.NIFTY50:
            state["note"] = "NIFTY 50 history unavailable — used the equal-weight index of the stocks"
        return allowed, state

    def bars(self, daily: pd.DataFrame) -> pd.DataFrame:
        """to_timeframe + indicators (with the daily-based filters)."""
        return self.indicators(self.to_timeframe(daily), daily)

    def scan(self, daily: pd.DataFrame, tf_bars: pd.DataFrame, names: dict[str, tuple[str, str]],
             live_prices: dict[str, float] | None = None) -> pd.DataFrame:
        """
        Stocks whose price hit a new 52-week high on the latest trading day (today, or the last
        working day when the market is closed): that day's High >= highest High of the previous
        252 trading days. With a live Upstox price, LTP above the prior high also counts (today, intraday).

        The buy plan uses the strategy settings: qty, initial SL, trailing SL (lowest low of the last
        TRAIL_BARS strategy bars), effective StopLoss and target.
        """
        d = daily.sort_values(["Symbol", "Date"])
        prior = d.groupby("Symbol")["High"].transform(
            lambda x: x.shift(1).rolling(self.DAILY_52W_BARS, min_periods=self.DAILY_52W_BARS).max())
        d = d.assign(Prior52WHigh=prior)
        market_day = d["Date"].max()                       # latest trading day in the data
        last = d.groupby("Symbol").tail(1)
        last = last[last["Date"] == market_day]            # stale / suspended stocks drop out
        trail = tf_bars.groupby("Symbol")["TrailLow"].last() if "TrailLow" in tf_bars else pd.Series(dtype=float)
        latest = tf_bars.groupby("Symbol").tail(1).set_index("Symbol") if len(tf_bars) else pd.DataFrame()
        # how many of the last 5 sessions also made a new high (momentum context)
        d["_hit"] = (d["High"] >= d["Prior52WHigh"]).astype(int)
        # volume surge for today's list: the latest day vs the prior days' average (a weekly bar is still partial)
        vb = self.s.volume_avg_bars
        vavg = d.groupby("Symbol")["Volume"].transform(lambda x: x.shift(1).rolling(vb, min_periods=vb).mean())
        day_vol_ratio = (d["Volume"] / vavg).where(vavg > 0)
        recent_hits = d.groupby("Symbol")["_hit"].apply(lambda x: int(x.tail(Limits.RECENT_HIT_DAYS).sum()))

        rows = []
        for _, r in last.iterrows():
            if pd.isna(r["Prior52WHigh"]):
                continue
            live = (live_prices or {}).get(r["Symbol"])
            hit_bar = r["High"] >= r["Prior52WHigh"]
            hit_live = live is not None and live >= r["Prior52WHigh"]
            if not (hit_bar or hit_live):
                continue
            price = live or r["Close"]
            info = latest.loc[r["Symbol"]].to_dict() if r["Symbol"] in latest.index else {}
            info["Close"] = price
            info["VolRatio"] = day_vol_ratio.get(r.name)
            atr = info.get("ATR")
            atr_stop = price - self.s.atr_stop_mult * atr if self.s.atr_stop_mult > 0 and atr == atr and atr else None
            p = self.sizer.size(price, self.s.capital, atr_stop)
            tl = trail.get(r["Symbol"])
            tsl = (round(float(tl), 2) if self.s.trail_mode == TrailMode.LOW and self.s.trail_bars > 0
                   and tl == tl and tl is not None and tl < price else None)
            notes = self.filter_notes(info)
            vr = info.get("VolRatio")
            stop = max(p["stop"], tsl or 0)
            name, industry = names.get(r["Symbol"], ("", ""))
            rows.append({
                "symbol": r["Symbol"],
                "name": name,
                "industry": industry,
                "hit_date": market_day.date().isoformat(),
                "hit_on": HitOn.LIVE if hit_live and not hit_bar else HitOn.DAY_HIGH,
                "price": round(price, 2),
                "price_source": PriceOrigin.UPSTOX_LTP if live else PriceOrigin.LAST_CLOSE,
                "day_high": round(float(r["High"]), 2),
                "prior_52w_high": round(float(r["Prior52WHigh"]), 2),
                "pct_vs_52w_high": round((price / r["Prior52WHigh"] - 1) * 100, 2),
                "hits_last_5_days": int(recent_hits.get(r["Symbol"], 0)),
                "fresh_breakout": int(recent_hits.get(r["Symbol"], 0)) <= 1,
                "qty": p["qty"],
                "investment": p["investment"],
                "initial_sl": p["stop"],
                "tsl": tsl,
                "stop_loss": round(stop, 2),
                "target": p["target"],
                "max_loss": round(p["qty"] * (stop - price), 2),
                "potential_gain": p["potential_gain"],
                "size_capped": p["capped"],
                "volume_ratio": round(float(vr), 2) if vr == vr and vr is not None else None,
                "filters_ok": not notes,
                "filter_note": "; ".join(notes) or None,
            })
        out = pd.DataFrame(rows)
        if not out.empty:
            out["_affordable"] = out["qty"] > 0
            out = (out.sort_values(["filters_ok", "_affordable", "fresh_breakout", "pct_vs_52w_high"],
                                   ascending=[False, False, False, False])
                      .drop(columns="_affordable").reset_index(drop=True))
        return out
