"""Market data tables: the NIFTY 100 universe and stored daily prices."""
from __future__ import annotations

from datetime import date, datetime

import pandas as pd
from psycopg.rows import tuple_row

from ..constants import DATE_FORMAT
from ..db import clean_value
from .base import Repository

PRICE_COLUMNS = ["Symbol", "Date", "Open", "High", "Low", "Close", "Volume"]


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
        with self.db.conn() as c:
            c.execute("DELETE FROM universe")
            c.cursor().executemany(
                "INSERT INTO universe (symbol, name, industry, isin, refreshed_at) VALUES (%s, %s, %s, %s, %s)",
                [(r["symbol"], r["name"], r["industry"], r["isin"], now) for r in rows])


class PriceRepository(Repository):
    def fetch_info(self, source: str, symbols: list[str]) -> dict[str, tuple[str, str, str | None]]:
        """{symbol: (fetched_on, first_date, requested_from)}"""
        with self.db.conn() as c:
            rows = c.execute("SELECT symbol, fetched_on, first_date, requested_from FROM price_meta "
                             "WHERE source = %s AND symbol = ANY(%s)", (source, list(symbols))).fetchall()
        return {r["symbol"]: (r["fetched_on"], r["first_date"], r["requested_from"]) for r in rows}

    def load(self, source: str, symbols: list[str]) -> pd.DataFrame:
        with self.db.conn() as c:
            cur = c.cursor(row_factory=tuple_row)
            cur.execute("SELECT symbol, date, open, high, low, close, volume FROM prices "
                        "WHERE source = %s AND symbol = ANY(%s) ORDER BY symbol, date", (source, list(symbols)))
            df = pd.DataFrame(cur.fetchall(), columns=PRICE_COLUMNS)
        for col in PRICE_COLUMNS[2:]:
            df[col] = df[col].astype("float64")
        df["Date"] = pd.to_datetime(df["Date"])
        return df

    def replace(self, source: str, symbol: str, df: pd.DataFrame, requested_from: str | None = None) -> None:
        """Replace one symbol's history for a source. requested_from = the start date that was asked for."""
        cv = clean_value
        rows = [(source, symbol, d.strftime(DATE_FORMAT), cv(o), cv(h), cv(lo), cv(cl), cv(v))
                for d, o, h, lo, cl, v in zip(pd.to_datetime(df["Date"]), df["Open"], df["High"], df["Low"],
                                              df["Close"], df["Volume"])]
        rows = list({r[2]: r for r in rows}.values())  # one row per date (last wins, as before)
        with self.db.conn() as c:
            c.execute("DELETE FROM prices WHERE source = %s AND symbol = %s", (source, symbol))
            with c.cursor().copy("COPY prices (source, symbol, date, open, high, low, close, volume) FROM STDIN") as copy:
                for r in rows:
                    copy.write_row(r)
            c.execute("INSERT INTO price_meta (source, symbol, fetched_on, first_date, last_date, requested_from)"
                      " VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (source, symbol) DO UPDATE SET"
                      " fetched_on = EXCLUDED.fetched_on, first_date = EXCLUDED.first_date,"
                      " last_date = EXCLUDED.last_date, requested_from = EXCLUDED.requested_from",
                      (source, symbol, date.today().isoformat(), rows[0][2] if rows else None,
                       rows[-1][2] if rows else None, requested_from))
