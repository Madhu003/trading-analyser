"""
NIFTY 100 constituents, straight from NSE Indices (symbol + ISIN).

The Upstox instrument key for an NSE equity is "NSE_EQ|<ISIN>", so the ISIN
column gives us Upstox keys without a hand-maintained list. The list is
refreshed weekly; data/nifty100.csv is a committed snapshot used offline.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .settings import BACKEND_DIR, Settings

log = logging.getLogger("screener")

NIFTY100_URL = "https://niftyindices.com/IndexConstituent/ind_nifty100list.csv"
SNAPSHOT = BACKEND_DIR / "data" / "nifty100.csv"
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


def _download(dest: Path) -> bool:
    try:
        import requests

        r = requests.get(NIFTY100_URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
        r.raise_for_status()
        if not r.text.startswith("Company Name"):
            raise ValueError("unexpected response")
        dest.write_text(r.text)
        log.info("[UNIVERSE] Refreshed NIFTY 100 list from NSE Indices")
        return True
    except Exception as exc:  # network down, NSE blocking, etc.
        log.warning("[UNIVERSE] Could not refresh NIFTY 100 list (%s); using saved copy", exc)
        return False


def load_universe(settings: Settings) -> list[Stock]:
    cached = settings.cache_path / "nifty100.csv"
    if not cached.exists() or time.time() - cached.stat().st_mtime > REFRESH_SECONDS:
        _download(cached)
    src = cached if cached.exists() else SNAPSHOT

    df = pd.read_csv(src)
    stocks = [
        Stock(r["Symbol"].strip(), r["Company Name"].strip(), r["Industry"].strip(), r["ISIN Code"].strip())
        for _, r in df.iterrows()
    ]
    if settings.symbols:
        wanted = set(settings.symbols)
        known = {s.symbol for s in stocks}
        missing = wanted - known
        if missing:
            log.warning("[UNIVERSE] Not in NIFTY 100, ignored: %s", ", ".join(sorted(missing)))
        stocks = [s for s in stocks if s.symbol in wanted]
    return stocks
