"""One function that runs everything: universe -> prices -> signals -> backtest -> outputs."""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from . import report
from .backtest import run_backtest
from .data import load_prices
from .settings import Settings, load_settings
from .strategy import add_indicators, current_signals, to_timeframe
from .universe import load_universe
from .upstox import UpstoxClient

log = logging.getLogger("screener")


def run(overrides: dict[str, Any] | None = None, settings: Settings | None = None,
        save: bool | None = None, verbose: bool = True) -> dict:
    """Returns a JSON-able result. Saved to the Google Sheet when configured (save_to_sheet)."""
    s = settings or load_settings(overrides)
    if verbose:
        report.print_settings(s)

    stocks = load_universe(s)
    if not stocks:
        raise ValueError("Universe is empty — check SYMBOLS")
    names = {x.symbol: (x.name, x.industry) for x in stocks}

    prices, source = load_prices(s, stocks)
    log.info("Loaded %d bars for %d symbols from %s", len(prices), prices["Symbol"].nunique(), source)
    tf_bars = add_indicators(to_timeframe(prices, s.timeframe), s)

    live = {}
    if s.use_live_ltp and s.has_upstox_token and source != "dummy":
        try:
            by_key = UpstoxClient(s).ltp([x.upstox_key for x in stocks])
            live = {x.symbol: by_key[x.upstox_key] for x in stocks if x.upstox_key in by_key}
            # Guard: history may be split-adjusted (Yahoo) while LTP is not, or vice versa.
            # A live price >20% away from the last close is almost always that mismatch.
            last = prices.groupby("Symbol")["Close"].last()
            bad = {k: v for k, v in live.items() if k in last and abs(v / last[k] - 1) > 0.20}
            for k, v in bad.items():
                log.warning("[UPSTOX] %s LTP %.2f vs last close %.2f — likely split/bonus mismatch, using close",
                            k, v, last[k])
                live.pop(k)
            log.info("Upstox LTP for %d symbols", len(live))
        except Exception as exc:
            log.warning("[UPSTOX] LTP failed (%s) — using last close", exc)

    result = {
        "run_at": datetime.now().isoformat(timespec="seconds"),
        "data_source": source,
        "live_prices": bool(live),
        "settings": s.public_dict(),
        "market_date": prices["Date"].max().date().isoformat(),
        "signals": current_signals(prices, tf_bars, s, names, live),
        "backtest": run_backtest(prices, tf_bars, s, live),
    }

    if verbose:
        report.print_result(result)
    result = report.to_jsonable(result)

    if save if save is not None else s.save_to_sheet:
        from .store import StoreError, connect

        try:
            result["sheet_url"] = connect(s).save_run(result)
        except StoreError as exc:
            log.warning("[SHEET] not saved: %s", exc)
            result["storage_error"] = str(exc)
        except Exception as exc:
            log.error("[SHEET] save failed: %s", exc)
            result["storage_error"] = f"{exc.__class__.__name__}: {exc}"
    return result
