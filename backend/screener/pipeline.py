"""One function that runs everything: universe -> prices -> signals -> backtest -> outputs."""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from . import report
from .backtest import run_backtest
from .data import load_prices
from .settings import Settings, load_settings
from .strategy import add_indicators, current_signals
from .universe import load_universe
from .upstox import UpstoxClient

log = logging.getLogger("screener")


def run(overrides: dict[str, Any] | None = None, settings: Settings | None = None,
        push_sheets: bool | None = None, verbose: bool = True) -> dict:
    s = settings or load_settings(overrides)
    if verbose:
        report.print_settings(s)

    stocks = load_universe(s)
    if not stocks:
        raise ValueError("Universe is empty — check SYMBOLS")
    names = {x.symbol: (x.name, x.industry) for x in stocks}

    prices, source = load_prices(s, stocks)
    log.info("Loaded %d bars for %d symbols from %s", len(prices), prices["Symbol"].nunique(), source)
    prices = add_indicators(prices, s)

    live = {}
    if s.use_live_ltp and s.has_upstox_token:
        try:
            by_key = UpstoxClient(s).ltp([x.upstox_key for x in stocks])
            live = {x.symbol: by_key[x.upstox_key] for x in stocks if x.upstox_key in by_key}
            log.info("Upstox LTP for %d symbols", len(live))
        except Exception as exc:
            log.warning("[UPSTOX] LTP failed (%s) — using last close", exc)

    result = {
        "run_at": datetime.now().isoformat(timespec="seconds"),
        "data_source": source,
        "live_prices": bool(live),
        "settings": s.public_dict(),
        "signals": current_signals(prices, s, names, live),
        "backtest": run_backtest(prices, s),
    }

    if verbose:
        report.print_result(result)
    result["files"] = report.save(result, s)

    if push_sheets if push_sheets is not None else s.google_sheet_write:
        try:
            from .sheets import push_to_sheets

            result["sheet_url"] = push_to_sheets(result, s)
        except Exception as exc:
            log.error("[SHEETS] upload failed: %s", exc)
            result["sheet_error"] = str(exc)
    return result
