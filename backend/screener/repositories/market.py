"""Market data tables: the NIFTY 100 universe and stored daily prices."""
from __future__ import annotations

from datetime import date, datetime

import pandas as pd

from ..constants import DATE_FORMAT
from ..db import clean_value
from .base import Repository


class UniverseRepository(Repository):
    def load(self) -> tuple[list[dict], str | None]:
        """(rows, refreshed_at)."""
        with self.db.conn() as c:
            rows = self.db.records(c, "SELECT symbol, name, industry, isin, refreshed_at FROM universe ORDER BY symbol")
        refreshed = rows[0]["refreshed_at"] if rows else None
        for r in rows:
            r.pop("refreshed_at")
        return rows, refreshed

    def replace(self, rows: list[dict]) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        with self.db.lock, self.db.conn() as c:
            c.execute("DELETE FROM universe")
            c.executemany("INSERT INTO universe (symbol, name, industry, isin, refreshed_at) VALUES (?, ?, ?, ?, ?)",
                          [(r["symbol"], r["name"], r["industry"], r["isin"], now) for r in rows])


class PriceRepository(Repository):
    def fetch_info(self, source: str, symbols: list[str]) -> dict[str, tuple[str, str, str | None]]:
        """{symbol: (fetched_on, first_date, requested_from)}"""
        with self.db.conn() as c:
            rows = c.execute(f"SELECT symbol, fetched_on, first_date, requested_from FROM price_meta WHERE source = ? "
                             f"AND symbol IN ({','.join('?' * len(symbols))})", (source, *symbols)).fetchall()
        return {r["symbol"]: (r["fetched_on"], r["first_date"], r["requested_from"]) for r in rows}

    def load(self, source: str, symbols: list[str]) -> pd.DataFrame:
        with self.db.conn() as c:
            df = pd.read_sql_query(
                f"SELECT symbol AS Symbol, date AS Date, open AS Open, high AS High, low AS Low, close AS Close, "
                f"volume AS Volume FROM prices WHERE source = ? AND symbol IN ({','.join('?' * len(symbols))}) "
                f"ORDER BY symbol, date", c, params=(source, *symbols))
        df["Date"] = pd.to_datetime(df["Date"])
        return df

    def replace(self, source: str, symbol: str, df: pd.DataFrame, requested_from: str | None = None) -> None:
        """Replace one symbol's history for a source. requested_from = the start date that was asked for."""
        cv = clean_value
        rows = [(source, symbol, d.strftime(DATE_FORMAT), cv(o), cv(h), cv(lo), cv(cl), cv(v))
                for d, o, h, lo, cl, v in zip(pd.to_datetime(df["Date"]), df["Open"], df["High"], df["Low"],
                                              df["Close"], df["Volume"])]
        with self.db.lock, self.db.conn() as c:
            c.execute("DELETE FROM prices WHERE source = ? AND symbol = ?", (source, symbol))
            c.executemany("INSERT OR REPLACE INTO prices VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
            c.execute("INSERT OR REPLACE INTO price_meta (source, symbol, fetched_on, first_date, last_date, requested_from)"
                      " VALUES (?, ?, ?, ?, ?, ?)",
                      (source, symbol, date.today().isoformat(), rows[0][2] if rows else None,
                       rows[-1][2] if rows else None, requested_from))
