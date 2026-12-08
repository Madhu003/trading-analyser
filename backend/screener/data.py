"""
Price history from Upstox only (official SDK). A dummy source exists only for automated tests.

MarketData.load() returns one long DataFrame (Date, Open, High, Low, Close, Volume, Symbol)
and the source actually used. Downloaded candles are stored in the database (prices table)
and refreshed once per day.
"""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from datetime import date, timedelta

import numpy as np
import pandas as pd

from .constants import LOGGER_NAME, DataSource, Limits, MarketFilter, MarketIndex, Timeframe
from .repositories import Repositories
from .settings import Settings
from .universe import Stock
from .upstox import UpstoxClient

log = logging.getLogger(LOGGER_NAME)

COLS = ["Date", "Open", "High", "Low", "Close", "Volume"]


class SplitAdjuster:
    """
    Upstox candles are not adjusted for splits/bonuses. A 1:2 split looks like a 50% crash and
    would fire a 30% stop-loss that never happened. Overnight drops that match a standard split
    ratio are treated as splits and earlier bars are scaled.
    """

    RATIOS = Limits.SPLIT_RATIOS  # new shares per old share

    def adjust(self, df: pd.DataFrame) -> pd.DataFrame:
        if len(df) < 2:
            return df
        df = df.copy()
        ratio = df["Close"].shift(1) / df["Open"]
        for i in np.where(ratio > Limits.SPLIT_DETECT_MIN_RATIO)[0]:
            r = ratio.iloc[i]
            match = next((k for k in self.RATIOS if abs(r / k - 1) < Limits.SPLIT_MATCH_TOLERANCE), None)
            if match:
                df.loc[: i - 1, ["Open", "High", "Low", "Close"]] /= match
                df.loc[: i - 1, "Volume"] *= match
                log.info("[DATA] split/bonus x%s adjusted on %s", match, df.loc[i, "Date"].date())
        return df


class PriceSource(ABC):
    """One market-data provider. fetch() returns {symbol: daily OHLCV DataFrame}."""

    name: str = ""
    cacheable = True

    def __init__(self, settings: Settings):
        self.s = settings

    @abstractmethod
    def fetch(self, stocks: list[Stock], start: str, end: str) -> dict[str, pd.DataFrame]:
        ...

    def available(self) -> bool:
        return True


class UpstoxPriceSource(PriceSource):
    name = DataSource.UPSTOX

    def available(self) -> bool:
        if not self.s.has_upstox_token:
            log.warning("[UPSTOX] no access token — skipping")
        return self.s.has_upstox_token

    def fetch(self, stocks, start, end):
        client, adjuster = UpstoxClient(self.s), SplitAdjuster()
        out = {}
        for s in stocks:
            try:
                df = client.daily_candles(s.upstox_key, start, end)
                if not df.empty:
                    out[s.symbol] = adjuster.adjust(df)
            except Exception as exc:
                log.warning("[UPSTOX] %s failed: %s", s.symbol, exc)
        return out


class DummyPriceSource(PriceSource):
    """Reproducible random walks — only for testing the pipeline."""

    name = DataSource.DUMMY
    cacheable = False

    def fetch(self, stocks, start, end):
        rng = np.random.default_rng(42)
        dates = pd.bdate_range(start, end)
        out = {}
        for i, s in enumerate(stocks):
            close = (300 + 37 * i) * np.cumprod(1 + rng.normal(0.0004, 0.018, len(dates)))
            out[s.symbol] = pd.DataFrame({
                "Date": dates,
                "Open": close * rng.uniform(0.995, 1.005, len(dates)),
                "High": close * rng.uniform(1.002, 1.02, len(dates)),
                "Low": close * rng.uniform(0.98, 0.998, len(dates)),
                "Close": close,
                "Volume": rng.integers(100_000, 5_000_000, len(dates)),
            })
        return out


class MarketData:
    """Chooses sources in order, serves from the database cache, downloads what's missing."""

    SOURCES = {cls.name: cls for cls in (UpstoxPriceSource, DummyPriceSource)}
    MIN_COVERAGE = Limits.MIN_SOURCE_COVERAGE

    def __init__(self, settings: Settings, repos: Repositories | None = None):
        self.s = settings
        self.prices = (repos or Repositories.for_schema(settings.db_schema)).prices

    def history_start(self) -> str:
        """Backtest start minus the lookback warm-up (a 52-week high needs a year of history first)."""
        bars = max(self.s.lookback_bars, self.s.trail_bars) + 2
        warmup = bars * 7 + 14 if self.s.timeframe == Timeframe.WEEKLY else int(bars * 1.5) + 10  # -> calendar days
        if self.s.trend_filter or self.s.market_filter != MarketFilter.OFF or self.s.trail_mode != "low":
            # 200-day averages need ~200 trading days before the first backtest day
            warmup = max(warmup, int(max(Limits.TREND_SMAS[-1], self.s.market_ema_days, self.s.trail_ema_days) * 1.5) + 20)
        return (date.fromisoformat(self.s.backtest_start) - timedelta(days=warmup)).isoformat()

    def source_order(self) -> list[str]:
        order = [self.s.data_source]
        if self.s.allow_dummy_fallback and DataSource.DUMMY not in order:
            order.append(DataSource.DUMMY)
        return order

    def load(self, stocks: list[Stock]) -> tuple[pd.DataFrame, str]:
        """(prices, source actually used)."""
        start, end = self.history_start(), self.s.end_date
        for name in self.source_order():
            source = self.SOURCES[name](self.s)
            if not source.available():
                continue
            frames = self._frames(source, stocks, start, end)
            if frames and len(frames) >= max(1, int(self.MIN_COVERAGE * len(stocks))):
                missing = sorted({s.symbol for s in stocks} - set(frames))
                if missing:
                    log.warning("[%s] no data for: %s", name.upper(), ", ".join(missing))
                return self._clean(frames, start, end), name
            log.warning("[%s] returned data for only %d/%d symbols", name.upper(), len(frames), len(stocks))
        raise RuntimeError(
            "No price data from Upstox. Log in to Upstox (Connect Upstox in the app, or `python main.py login`) "
            "— tokens expire every day around 3:30 AM IST."
        )

    def market_index(self) -> pd.DataFrame | None:
        """NIFTY 50 daily candles from Upstox for the market filter (cached like stock prices); None if unavailable."""
        if self.s.market_filter != MarketFilter.NIFTY50 or self.s.data_source != DataSource.UPSTOX:
            return None
        start, end, sym = self.history_start(), self.s.end_date, MarketIndex.SYMBOL
        df = self._cached(DataSource.UPSTOX, [sym], start).get(sym)
        if df is None:
            if not self.s.has_upstox_token:
                return None
            try:
                df = UpstoxClient(self.s).daily_candles(MarketIndex.KEY, start, end)
            except Exception as exc:
                log.warning("[UPSTOX] NIFTY 50 history failed: %s", exc)
                return None
            if df.empty:
                return None
            self.prices.replace(DataSource.UPSTOX, sym, df, requested_from=start)
        df = df.copy()
        df["Date"] = pd.to_datetime(df["Date"])
        return df[(df["Date"] >= start) & (df["Date"] <= end) & (df["Close"] > 0)].reset_index(drop=True)

    # ------------------------------------------------------------ internals
    def _frames(self, source: PriceSource, stocks, start, end) -> dict[str, pd.DataFrame]:
        if not source.cacheable:
            return source.fetch(stocks, start, end)
        frames = self._cached(source.name, [x.symbol for x in stocks], start)
        todo = [x for x in stocks if x.symbol not in frames]
        if todo:
            log.info("[%s] downloading %d symbols (%d from the database)", source.name.upper(), len(todo), len(frames))
            for sym, df in source.fetch(todo, start, end).items():
                self.prices.replace(source.name, sym, df, requested_from=start)
                frames[sym] = df
        return frames

    def _cached(self, source: str, symbols: list[str], start: str) -> dict[str, pd.DataFrame]:
        """
        Symbols downloaded today whose history covers `start` — either the data starts by then,
        or we already asked for that range (stocks listed later simply have no earlier data;
        re-downloading them every run made results drift).
        """
        meta = self.prices.fetch_info(source, symbols)
        today = date.today().isoformat()
        fresh = [sym for sym, (fetched, first, requested) in meta.items()
                 if fetched == today and first and (
                     pd.Timestamp(first) <= pd.Timestamp(start) + pd.Timedelta(days=Limits.CACHE_START_SLACK_DAYS)
                     or (requested and requested <= start))]
        if not fresh:
            return {}
        df = self.prices.load(source, fresh)
        return {sym: g.drop(columns="Symbol").reset_index(drop=True) for sym, g in df.groupby("Symbol")}

    @staticmethod
    def _clean(frames: dict[str, pd.DataFrame], start: str, end: str) -> pd.DataFrame:
        df = pd.concat([f.assign(Symbol=sym) for sym, f in frames.items()], ignore_index=True)
        df = df[(df["Date"] >= start) & (df["Date"] <= end)]
        df[COLS[1:]] = df[COLS[1:]].apply(pd.to_numeric, errors="coerce")
        df = df.dropna(subset=["Open", "High", "Low", "Close"])
        # Upstox returns 0-price candles for days before a stock listed (e.g. MAZDOCK pre-2020)
        df = df[(df[["Open", "High", "Low", "Close"]] > 0).all(axis=1)]
        return df.sort_values(["Symbol", "Date"]).reset_index(drop=True)
