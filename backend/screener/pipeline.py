"""Runs everything: universe -> prices -> signals -> backtest -> save to the database."""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

import pandas as pd

from .backtest import Backtester
from .constants import IST, LOGGER_NAME, DataSource, Limits
from .data import MarketData
from .repositories import Repositories
from .report import ConsoleReport, ResultSerializer
from .settings import Settings
from .strategy import BreakoutStrategy
from .universe import Stock, Universe
from .upstox import UpstoxClient

log = logging.getLogger(LOGGER_NAME)


class ScreenerPipeline:
    """One screen + backtest run for a Settings object."""

    LTP_MAX_GAP = Limits.LTP_MAX_GAP

    def __init__(self, settings: Settings):
        self.s = settings
        self.repos = Repositories.for_schema(settings.db_schema)
        self.universe = Universe(settings, self.repos)
        self.market = MarketData(settings, self.repos)
        self.strategy = BreakoutStrategy(settings)
        self.backtester = Backtester(settings)
        self.console = ConsoleReport()

    @classmethod
    def from_overrides(cls, overrides: dict[str, Any] | None = None) -> "ScreenerPipeline":
        return cls(Settings.load(overrides))

    def run(self, save: bool | None = None, verbose: bool = True) -> dict:
        """Returns a JSON-able result, saved to the database unless save=False."""
        s = self.s
        if verbose:
            self.console.settings(s)

        stocks = self.universe.stocks()
        if not stocks:
            raise ValueError("Universe is empty — check SYMBOLS")
        prices, source = self.market.load(stocks)
        log.info("Loaded %d bars for %d symbols from %s", len(prices), prices["Symbol"].nunique(), source)
        tf_bars = self.strategy.bars(prices)
        live = self._live_prices(stocks, prices, source)
        regime, market = self.strategy.market_regime(prices, self.market.market_index())

        result = {
            "run_at": datetime.now(IST).isoformat(timespec="seconds"),   # IST, with its offset (the server clock is UTC)
            "data_source": source,
            "live_prices": bool(live),
            "settings": s.public_dict(),
            "market_date": prices["Date"].max().date().isoformat(),
            "signals": self.strategy.scan(prices, tf_bars, {x.symbol: (x.name, x.industry) for x in stocks}, live),
            "backtest": self.backtester.run(prices, tf_bars, live, regime),
        }
        result["backtest"]["summary"]["market"] = market   # saved with the run (summary JSON)
        if verbose:
            self.console.result(result)
        result = ResultSerializer.to_jsonable(result)
        if save if save is not None else s.save_runs:
            self._save(result)
        return result

    # ------------------------------------------------------------ steps
    def _live_prices(self, stocks: list[Stock], prices: pd.DataFrame, source: str) -> dict[str, float]:
        if not (self.s.use_live_ltp and self.s.has_upstox_token and source != DataSource.DUMMY):
            return {}
        try:
            by_key = UpstoxClient(self.s).ltp([x.upstox_key for x in stocks])
        except Exception as exc:
            log.warning("[UPSTOX] LTP failed (%s) — using last close", exc)
            return {}
        live = {x.symbol: by_key[x.upstox_key] for x in stocks if x.upstox_key in by_key}
        # Guard: if a split/bonus wasn't detected in the history, LTP and the last close disagree hugely.
        last = prices.groupby("Symbol")["Close"].last()
        for k, v in [(k, v) for k, v in live.items() if k in last and abs(v / last[k] - 1) > self.LTP_MAX_GAP]:
            log.warning("[UPSTOX] %s LTP %.2f vs last close %.2f — likely split/bonus mismatch, using close", k, v, last[k])
            live.pop(k)
        log.info("Upstox LTP for %d symbols", len(live))
        return live

    def _save(self, result: dict) -> None:
        try:
            result["run_id"] = self.repos.runs.save(result, self.s.keep_runs)
        except Exception as exc:
            log.error("[DB] save failed: %s", exc)
            result["storage_error"] = f"{exc.__class__.__name__}: {exc}"
