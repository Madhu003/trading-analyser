"""
NIFTY 100 constituents, straight from NSE Indices (symbol + ISIN).

The Upstox instrument key for an NSE equity is "NSE_EQ|<ISIN>", so the ISIN column gives
Upstox keys without a hand-maintained list. The list is stored in the database (universe
table) and refreshed from NSE weekly.
"""
from __future__ import annotations

import io
import logging
import time
from dataclasses import dataclass
from datetime import datetime

import pandas as pd

from .constants import LOGGER_NAME, NSE
from .repositories import Repositories
from .settings import Settings

log = logging.getLogger(LOGGER_NAME)


@dataclass(frozen=True)
class Stock:
    symbol: str
    name: str
    industry: str
    isin: str

    @property
    def upstox_key(self) -> str:
        return f"{NSE.INSTRUMENT_PREFIX}|{self.isin}"



class Universe:
    """The tradable list: NIFTY 100, optionally narrowed by settings.symbols."""

    NSE_URL = NSE.NIFTY100_CSV_URL
    REFRESH_SECONDS = NSE.UNIVERSE_REFRESH_SECONDS
    MEMORY_SECONDS = NSE.UNIVERSE_MEMORY_SECONDS
    _memory: tuple[float, list[dict]] | None = None  # shared across instances

    def __init__(self, settings: Settings, repos: Repositories | None = None):
        self.s = settings
        self.repo = (repos or Repositories.for_schema(settings.db_schema)).universe

    # ------------------------------------------------------------ public
    def stocks(self) -> list[Stock]:
        stocks = [Stock(r["symbol"], r["name"], r["industry"], r["isin"]) for r in self._rows()]
        if self.s.symbols:
            wanted = set(self.s.symbols)
            missing = wanted - {s.symbol for s in stocks}
            if missing:
                log.warning("[UNIVERSE] Not in NIFTY 100, ignored: %s", ", ".join(sorted(missing)))
            stocks = [s for s in stocks if s.symbol in wanted]
        return stocks

    def get(self, symbol: str) -> Stock | None:
        symbol = symbol.upper()
        return next((s for s in self.stocks() if s.symbol == symbol), None)

    def names(self) -> dict[str, tuple[str, str]]:
        return {x.symbol: (x.name, x.industry) for x in self.stocks()}

    # ------------------------------------------------------------ loading
    def _rows(self) -> list[dict]:
        cls = type(self)
        if cls._memory and time.time() - cls._memory[0] < self.MEMORY_SECONDS:
            return cls._memory[1]
        stored, refreshed = self.repo.load()
        fresh = refreshed and (datetime.now() - datetime.fromisoformat(refreshed)).total_seconds() < self.REFRESH_SECONDS
        rows = stored if stored and fresh else []
        if not rows:
            try:
                rows = self._download()
                log.info("[UNIVERSE] refreshed NIFTY 100 list from NSE Indices (%d stocks)", len(rows))
                self.repo.replace(rows)
            except Exception as exc:
                log.warning("[UNIVERSE] NSE download failed (%s)", exc)
                rows = stored  # a stale copy is better than nothing
        if not rows:
            raise RuntimeError("Could not load the NIFTY 100 list: NSE Indices unreachable and nothing stored in the database yet.")
        cls._memory = (time.time(), rows)
        return rows

    def _download(self) -> list[dict]:
        import requests

        r = requests.get(self.NSE_URL, headers={"User-Agent": NSE.USER_AGENT}, timeout=20)
        r.raise_for_status()
        if not r.text.startswith(NSE.CSV_FIRST_COLUMN):
            raise ValueError("unexpected response from NSE Indices")
        df = pd.read_csv(io.StringIO(r.text))
        return [{"symbol": x["Symbol"].strip(), "name": x["Company Name"].strip(),
                 "industry": x["Industry"].strip(), "isin": x["ISIN Code"].strip()} for _, x in df.iterrows()]
