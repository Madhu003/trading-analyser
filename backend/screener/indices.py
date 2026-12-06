"""
Stock lists of NSE indices (NIFTY 50, Bank, IT ...), straight from NSE Indices, for picking what to trade.

Each list is a CSV with the ISIN of every member; the Upstox key of an NSE share is "NSE_EQ|<ISIN>".
Lists are kept in the key/value table (refreshed weekly) and in memory, so NSE is asked rarely and a
stale copy is used when NSE is unreachable.
"""
from __future__ import annotations

import io
import json
import logging
import time
from datetime import datetime

from .constants import LOGGER_NAME, NSE
from .repositories import Repositories

log = logging.getLogger(LOGGER_NAME)

_BASE = "https://niftyindices.com/IndexConstituent/ind_{}list.csv"

# id -> (name, csv slug on niftyindices.com)
INDEX_LISTS: dict[str, tuple[str, str]] = {
    "nifty50": ("NIFTY 50", "nifty50"),
    "niftynext50": ("NIFTY Next 50", "niftynext50"),
    "nifty100": ("NIFTY 100", "nifty100"),
    "niftybank": ("NIFTY Bank", "niftybank"),
    "niftyit": ("NIFTY IT", "niftyit"),
    "niftyauto": ("NIFTY Auto", "niftyauto"),
    "niftypharma": ("NIFTY Pharma", "niftypharma"),
    "niftyfmcg": ("NIFTY FMCG", "niftyfmcg"),
    "niftymetal": ("NIFTY Metal", "niftymetal"),
    "niftyenergy": ("NIFTY Energy", "niftyenergy"),
    "niftyrealty": ("NIFTY Realty", "niftyrealty"),
    "niftymidcap50": ("NIFTY Midcap 50", "niftymidcap50"),
    "niftymidcap100": ("NIFTY Midcap 100", "niftymidcap100"),
}


def equity_key(isin: str) -> str:
    return f"{NSE.INSTRUMENT_PREFIX}|{isin}"


class IndexLists:
    REFRESH_SECONDS = NSE.UNIVERSE_REFRESH_SECONDS
    _memory: dict[str, tuple[float, list[dict]]] = {}

    def __init__(self, repos: Repositories):
        self.repos = repos

    @staticmethod
    def catalogue() -> list[dict]:
        return [{"id": k, "name": v[0]} for k, v in INDEX_LISTS.items()]

    def members(self, index_id: str) -> list[dict]:
        """[{key, symbol, name, industry}] of the index, sorted by symbol."""
        if index_id not in INDEX_LISTS:
            raise KeyError(index_id)
        hit = self._memory.get(index_id)
        if hit and time.time() - hit[0] < 6 * 3600:
            return hit[1]
        kv_key = f"index:{index_id}"
        raw, updated = self.repos.kv.get(kv_key)
        stored = json.loads(raw) if raw else []
        fresh = bool(stored and updated and (datetime.now() - datetime.fromisoformat(updated).replace(tzinfo=None))
                     .total_seconds() < self.REFRESH_SECONDS)
        rows = stored if fresh else []
        if not rows:
            try:
                rows = self._download(INDEX_LISTS[index_id][1])
                self.repos.kv.set(kv_key, json.dumps(rows))
                log.info("[INDEX] %s list refreshed from NSE Indices (%d stocks)", index_id, len(rows))
            except Exception as exc:
                log.warning("[INDEX] %s download failed (%s)", index_id, exc)
                rows = stored
        if not rows:
            raise RuntimeError(f"Couldn't load the {INDEX_LISTS[index_id][0]} list from NSE Indices")
        rows = sorted(rows, key=lambda r: r["symbol"])
        self._memory[index_id] = (time.time(), rows)
        return rows

    @staticmethod
    def _download(slug: str) -> list[dict]:
        import pandas as pd
        import requests

        r = requests.get(_BASE.format(slug), headers={"User-Agent": NSE.USER_AGENT}, timeout=20)
        r.raise_for_status()
        if not r.text.startswith(NSE.CSV_FIRST_COLUMN):
            raise ValueError("unexpected response from NSE Indices")
        df = pd.read_csv(io.StringIO(r.text))
        return [{"key": equity_key(x["ISIN Code"].strip()), "symbol": x["Symbol"].strip(), "name": x["Company Name"].strip(),
                 "industry": x["Industry"].strip()} for _, x in df.iterrows()]
