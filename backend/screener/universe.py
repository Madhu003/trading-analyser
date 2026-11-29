"""
NIFTY 100 constituents, straight from NSE Indices (symbol + ISIN).

The Upstox instrument key for an NSE equity is "NSE_EQ|<ISIN>", so the ISIN
column gives us Upstox keys without a hand-maintained list. The list is
stored in the Google Sheet (Universe tab) and refreshed from NSE weekly.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .settings import Settings

log = logging.getLogger("screener")

NIFTY100_URL = "https://niftyindices.com/IndexConstituent/ind_nifty100list.csv"
REFRESH_SECONDS = 7 * 24 * 3600


@dataclass(frozen=True)
class Stock:
    symbol: str
    name: str
    industry: str
    isin: str

    @property
    def upstox_key(self) -> str:
        return f"NSE_EQ|{self.isin}"

    @property
    def yf_ticker(self) -> str:
        return f"{self.symbol}.NS"


def _download() -> list[dict]:
    import io

    import requests

    r = requests.get(NIFTY100_URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
    r.raise_for_status()
    if not r.text.startswith("Company Name"):
        raise ValueError("unexpected response from NSE Indices")
    df = pd.read_csv(io.StringIO(r.text))
    return [{"symbol": x["Symbol"].strip(), "name": x["Company Name"].strip(),
             "industry": x["Industry"].strip(), "isin": x["ISIN Code"].strip()} for _, x in df.iterrows()]


_memory: dict[str, tuple[float, list[dict]]] = {}


def _rows(settings: Settings) -> list[dict]:
    """
    NIFTY 100 list. Source of truth is the sheet's Universe tab, refreshed from NSE
    once a week. Without a sheet it's downloaded from NSE and kept in memory.
    """
    from .store import StoreError, connect

    if "rows" in _memory and time.time() - _memory["rows"][0] < 6 * 3600:
        return _memory["rows"][1]

    store = None
    stored, refreshed = [], None
    try:
        store = connect(settings)
        stored, refreshed = store.load_universe()
    except StoreError as exc:
        log.info("[UNIVERSE] sheet not available (%s)", exc)

    fresh = refreshed and (datetime.now() - datetime.fromisoformat(refreshed)).total_seconds() < REFRESH_SECONDS
    rows = stored if stored and fresh else []
    if not rows:
        try:
            rows = _download()
            log.info("[UNIVERSE] refreshed NIFTY 100 list from NSE Indices (%d stocks)", len(rows))
            if store:
                store.save_universe(rows)
        except Exception as exc:
            log.warning("[UNIVERSE] NSE download failed (%s)", exc)
            rows = stored  # stale sheet copy is better than nothing
    if not rows:
        raise RuntimeError("Could not load the NIFTY 100 list: NSE Indices unreachable and no Universe tab in the sheet.")
    _memory["rows"] = (time.time(), rows)
    return rows


def load_universe(settings: Settings) -> list[Stock]:
    stocks = [Stock(r["symbol"], r["name"], r["industry"], r["isin"]) for r in _rows(settings)]
    if settings.symbols:
        wanted = set(settings.symbols)
        missing = wanted - {s.symbol for s in stocks}
        if missing:
            log.warning("[UNIVERSE] Not in NIFTY 100, ignored: %s", ", ".join(sorted(missing)))
        stocks = [s for s in stocks if s.symbol in wanted]
    return stocks
