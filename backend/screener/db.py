"""
SQLite database — every piece of app data lives in backend/db/trading.sqlite3.

Tables
  prices          daily OHLCV per (source, symbol, date) — the market-data cache
  price_meta      when each (source, symbol) was last downloaded
  universe        NIFTY 100 constituents (symbol, name, industry, isin)
  runs            one row per screen + backtest run (settings, summaries, report as JSON)
  signals         buy candidates of a run          ┐
  ledger          every backtest trade of a run    │ all keyed by run_id
  equity_curve    daily equity / benchmark / DD    │ (older runs pruned: keep_runs)
  monthly_returns, yearly, exit_breakdown, per_symbol ┘
  orders          every order sent to Upstox + the broker's latest status (sync)
  tool_positions  positions opened from this app (kept apart from shares bought directly in Upstox)
  kv              small key/values (today's Upstox access token)

All queries live in screener/repositories/ — this module only owns the connection,
the schema and migrations.

Uses the standard library sqlite3 in WAL mode, so the API and a CLI/cron run can use
the database at the same time. Open it with any SQLite tool (e.g. DB Browser for SQLite)
to inspect or query the data.
"""
from __future__ import annotations

import json
import logging
import sqlite3
import threading
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable

import pandas as pd

from .constants import DATE_FORMAT, LOGGER_NAME, Paths

log = logging.getLogger(LOGGER_NAME)

DB_DIR = Path(__file__).resolve().parent.parent / Paths.DB_DIR
DEFAULT_DB = DB_DIR / Paths.DB_FILE

SCHEMA = """
CREATE TABLE IF NOT EXISTS prices (
    source TEXT NOT NULL, symbol TEXT NOT NULL, date TEXT NOT NULL,
    open REAL, high REAL, low REAL, close REAL, volume REAL,
    PRIMARY KEY (source, symbol, date)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS price_meta (
    source TEXT NOT NULL, symbol TEXT NOT NULL, fetched_on TEXT NOT NULL,
    first_date TEXT, last_date TEXT, PRIMARY KEY (source, symbol)
);
CREATE TABLE IF NOT EXISTS universe (
    symbol TEXT PRIMARY KEY, name TEXT, industry TEXT, isin TEXT, refreshed_at TEXT
);
CREATE TABLE IF NOT EXISTS runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT, run_at TEXT NOT NULL, data_source TEXT, market_date TEXT,
    live_prices INTEGER, settings TEXT, summary TEXT, portfolio TEXT, trust TEXT, report TEXT
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT, time TEXT NOT NULL, mode TEXT, action TEXT, symbol TEXT,
    qty INTEGER, price REAL, stop_loss REAL, target REAL, value REAL, status TEXT,
    order_id TEXT, gtt_id TEXT, message TEXT
);
CREATE INDEX IF NOT EXISTS orders_symbol_time ON orders (symbol, time);
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS tool_positions (
    id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT NOT NULL, qty INTEGER NOT NULL,
    plan_price REAL, fill_price REAL, stop_loss REAL, target REAL,
    gtt_id TEXT, entry_order_id TEXT, exit_order_id TEXT, buy_order_row INTEGER, sell_order_row INTEGER,
    status TEXT NOT NULL, exit_price REAL, exit_reason TEXT, pnl REAL, note TEXT, outside_qty INTEGER,
    created_at TEXT, opened_at TEXT, closed_at TEXT, updated_at TEXT
);
CREATE INDEX IF NOT EXISTS tool_positions_symbol ON tool_positions (symbol, status);
"""


def clean_value(v: Any) -> Any:
    """Python value -> something sqlite3 can store."""
    if v is None:
        return None
    if isinstance(v, float) and v != v:
        return None
    if isinstance(v, (dict, list)):
        return json.dumps(v)
    if isinstance(v, (pd.Timestamp, datetime, date)):
        return v.isoformat()[:10] if isinstance(v, (pd.Timestamp, date)) and not isinstance(v, datetime) else str(v)
    if hasattr(v, "item"):  # numpy scalar
        return v.item()
    return v


class Database:
    """One SQLite file; use Database.open(path) to share a single instance per file."""

    _instances: dict[str, "Database"] = {}

    @classmethod
    def open(cls, path: Path | str | None = None) -> "Database":
        key = str(Path(path) if path else DEFAULT_DB)
        if key not in cls._instances:
            cls._instances[key] = cls(Path(key))
        return cls._instances[key]

    def __init__(self, path: Path = DEFAULT_DB):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()  # serialises writes from API threads
        with self.conn() as c:
            c.executescript(SCHEMA)
            # migrations: add columns introduced after the first release
            have = self.columns(c, "orders")
            for col in ("broker_status", "synced_at"):
                if col not in have:
                    c.execute(f'ALTER TABLE orders ADD COLUMN "{col}" TEXT')
            if "outside_qty" not in self.columns(c, "tool_positions"):
                c.execute("ALTER TABLE tool_positions ADD COLUMN outside_qty INTEGER")
            if "requested_from" not in self.columns(c, "price_meta"):
                c.execute("ALTER TABLE price_meta ADD COLUMN requested_from TEXT")

    @contextmanager
    def conn(self):
        c = sqlite3.connect(self.path, timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA foreign_keys=ON")
        try:
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise
        finally:
            c.close()

    # ------------------------------------------------------------ helpers for repositories
    @staticmethod
    def columns(c, table: str) -> list[str]:
        return [r["name"] for r in c.execute(f'PRAGMA table_info("{table}")')]

    def insert_records(self, c, table: str, rows: list[dict], fixed: dict | None = None):
        """Insert dict rows into a run table, creating it / adding new columns as needed."""
        fixed = fixed or {}
        keys: list[str] = list(fixed)
        for r in rows:
            for k in r:
                if k not in keys:
                    keys.append(k)
        existing = self.columns(c, table)
        if not existing:
            cols = ", ".join(f'"{k}"' for k in keys)
            c.execute(f'CREATE TABLE "{table}" ({cols})')
            if "run_id" in fixed:
                c.execute(f'CREATE INDEX IF NOT EXISTS "{table}_run" ON "{table}" (run_id)')
        else:
            for k in keys:
                if k not in existing:
                    c.execute(f'ALTER TABLE "{table}" ADD COLUMN "{k}"')
        if not rows:
            return
        cols = ", ".join(f'"{k}"' for k in keys)
        marks = ", ".join("?" for _ in keys)
        c.executemany(f'INSERT INTO "{table}" ({cols}) VALUES ({marks})',
                      [[clean_value({**fixed, **r}.get(k)) for k in keys] for r in rows])

    @staticmethod
    def records(c, sql: str, params: Iterable = ()) -> list[dict]:
        return [dict(r) for r in c.execute(sql, tuple(params))]
