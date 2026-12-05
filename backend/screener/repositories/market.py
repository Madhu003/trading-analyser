"""Market data tables: the NIFTY 100 universe and stored daily prices."""
from __future__ import annotations

from datetime import date, datetime

import pandas as pd
from sqlalchemy import delete, insert, select
from sqlalchemy.dialects.sqlite import insert as upsert

from ..constants import DATE_FORMAT
from ..db import Price, PriceMeta, UniverseStock, clean_value
from .base import Repository

PRICE_COLUMNS = ["Symbol", "Date", "Open", "High", "Low", "Close", "Volume"]


class UniverseRepository(Repository):
    def load(self) -> tuple[list[dict], str | None]:
        """(rows, refreshed_at)."""
        with self.db.conn() as c:
            rows = self.db.records(c, select(UniverseStock).order_by(UniverseStock.symbol))
        refreshed = rows[0]["refreshed_at"] if rows else None
        for r in rows:
            r.pop("refreshed_at")
        return rows, refreshed

    def replace(self, rows: list[dict]) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        with self.db.conn() as c:
            c.execute(delete(UniverseStock))
            if rows:
                c.execute(insert(UniverseStock), [{"symbol": r["symbol"], "name": r["name"], "industry": r["industry"],
                                                   "isin": r["isin"], "refreshed_at": now} for r in rows])


class PriceRepository(Repository):
    def fetch_info(self, source: str, symbols: list[str]) -> dict[str, tuple[str, str, str | None]]:
        """{symbol: (fetched_on, first_date, requested_from)}"""
        with self.db.conn() as c:
            rows = self.db.records(c, select(PriceMeta).where(PriceMeta.source == source, PriceMeta.symbol.in_(list(symbols))))
        return {r["symbol"]: (r["fetched_on"], r["first_date"], r["requested_from"]) for r in rows}

    def load(self, source: str, symbols: list[str]) -> pd.DataFrame:
        stmt = (select(Price.symbol, Price.date, Price.open, Price.high, Price.low, Price.close, Price.volume)
                .where(Price.source == source, Price.symbol.in_(list(symbols))).order_by(Price.symbol, Price.date))
        with self.db.conn() as c:
            df = pd.DataFrame(c.execute(stmt).all(), columns=PRICE_COLUMNS)
        for col in PRICE_COLUMNS[2:]:
            df[col] = df[col].astype("float64")
        df["Date"] = pd.to_datetime(df["Date"])
        return df

    def replace(self, source: str, symbol: str, df: pd.DataFrame, requested_from: str | None = None) -> None:
        """Replace one symbol's history for a source. requested_from = the start date that was asked for."""
        cv = clean_value
        rows = {}
        for d, o, h, lo, cl, v in zip(pd.to_datetime(df["Date"]), df["Open"], df["High"], df["Low"], df["Close"], df["Volume"]):
            day = d.strftime(DATE_FORMAT)
            rows[day] = {"source": source, "symbol": symbol, "date": day, "open": cv(o), "high": cv(h), "low": cv(lo),
                         "close": cv(cl), "volume": cv(v)}          # one row per date (last wins)
        ordered = [rows[k] for k in sorted(rows)]
        meta = {"source": source, "symbol": symbol, "fetched_on": date.today().isoformat(),
                "first_date": ordered[0]["date"] if ordered else None, "last_date": ordered[-1]["date"] if ordered else None,
                "requested_from": requested_from}
        with self.db.conn() as c:
            c.execute(delete(Price).where(Price.source == source, Price.symbol == symbol))
            if ordered:
                c.execute(insert(Price), ordered)
            stmt = upsert(PriceMeta).values(**meta)
            c.execute(stmt.on_conflict_do_update(index_elements=["source", "symbol"],
                                                 set_={k: stmt.excluded[k] for k in meta if k not in ("source", "symbol")}))
