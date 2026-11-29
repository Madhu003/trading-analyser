"""Candles for one stock, drawn with the latest run's strategy settings."""
from __future__ import annotations

import pandas as pd

from screener.constants import DAILY_52W_BARS, DATE_FORMAT, Limits, Timeframe, values
from screener.data import MarketData
from screener.repositories import Repositories
from screener.settings import Settings
from screener.strategy import BreakoutStrategy
from screener.universe import Universe

from ..errors import NotFound, Unavailable, Unprocessable

# settings of the latest run that must NOT be reused for a chart (data always comes from the current source)
SKIP = {"symbols", "upstox_connected", "end_date", "data_source", "allow_dummy_fallback"}


class ChartService:
    def __init__(self, repos: Repositories):
        self.repos = repos

    def chart(self, symbol: str, tf: str | None) -> dict:
        symbol = symbol.upper()
        last = self.repos.runs.latest() or {}
        last_settings = last.get("settings") or {}
        overrides = {k: v for k, v in last_settings.items() if k not in SKIP}
        overrides["symbols"] = [symbol]
        try:
            s = Settings.load(overrides)
        except ValueError as exc:
            raise Unprocessable(str(exc))
        stocks = Universe(s, self.repos).stocks()
        if not stocks:
            raise NotFound(f"{symbol} is not in NIFTY 100")
        try:
            df, source = MarketData(s, self.repos).load(stocks)
        except RuntimeError as exc:
            raise Unavailable(str(exc))

        tf = tf if tf in values(Timeframe) else s.timeframe
        if tf != (last_settings.get("timeframe") or tf):
            s.lookback_bars = 52 if tf == Timeframe.WEEKLY else DAILY_52W_BARS  # keep "52 weeks" when switching view
        s.timeframe = tf
        df = BreakoutStrategy(s).bars(df)
        df = df[df["Date"] >= df["Date"].max() - pd.Timedelta(days=365 * Limits.CHART_YEARS)]
        rows = list(df.itertuples(index=False))
        t = lambda d: d.strftime(DATE_FORMAT)  # noqa: E731
        return {
            "symbol": symbol, "name": stocks[0].name, "source": source, "timeframe": tf, "trail_bars": s.trail_bars,
            "candles": [{"time": t(r.Date), "open": round(r.Open, 2), "high": round(r.High, 2), "low": round(r.Low, 2),
                         "close": round(r.Close, 2), "volume": float(r.Volume) if r.Volume == r.Volume else 0.0}
                        for r in rows],
            "high52": [{"time": t(r.Date), "value": round(r.Prior52WHigh, 2)} for r in rows if r.Prior52WHigh == r.Prior52WHigh],
            "trail": [{"time": t(r.Date), "value": round(r.TrailLow, 2)} for r in rows if r.TrailLow == r.TrailLow],
            "trades": [x for x in (last.get("backtest") or {}).get("ledger", []) if x.get("symbol") == symbol],
            "signal": next((x for x in last.get("signals", []) if x.get("symbol") == symbol), None),
        }
