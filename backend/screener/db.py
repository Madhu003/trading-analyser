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

log = logging.getLogger("screener")

DB_DIR = Path(__file__).resolve().parent.parent / "db"
DEFAULT_DB = DB_DIR / "trading.sqlite3"

# run tables: result path -> table
RUN_TABLES = {
    "signals": ("signals",),
    "ledger": ("backtest", "ledger"),
    "equity_curve": ("backtest", "equity_curve"),
    "monthly_returns": ("backtest", "monthly"),
    "yearly": ("backtest", "yearly"),
    "exit_breakdown": ("backtest", "exit_breakdown"),
    "per_symbol": ("backtest", "per_symbol"),
}
RUN_JSON = {  # runs column -> result path
    "settings": ("settings",), "summary": ("backtest", "summary"), "portfolio": ("backtest", "portfolio"),
    "trust": ("backtest", "trust"), "report": ("backtest", "report"),
}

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


def _clean(v: Any) -> Any:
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


def _get(d: dict, path: tuple):
    for p in path:
        d = d.get(p) if isinstance(d, dict) else None
    return d


def _put(d: dict, path: tuple, value):
    for p in path[:-1]:
        d = d.setdefault(p, {})
    d[path[-1]] = value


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
        self._lock = threading.Lock()
        with self.conn() as c:
            c.executescript(SCHEMA)
            # migrations: add columns introduced after the first release
            have = self._columns(c, "orders")
            for col in ("broker_status", "synced_at"):
                if col not in have:
                    c.execute(f'ALTER TABLE orders ADD COLUMN "{col}" TEXT')
            if "outside_qty" not in self._columns(c, "tool_positions"):
                c.execute("ALTER TABLE tool_positions ADD COLUMN outside_qty INTEGER")
            if "requested_from" not in self._columns(c, "price_meta"):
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

    # ------------------------------------------------------------ generic
    @staticmethod
    def _columns(c, table: str) -> list[str]:
        return [r["name"] for r in c.execute(f'PRAGMA table_info("{table}")')]

    def _insert_records(self, c, table: str, rows: list[dict], fixed: dict | None = None):
        """Insert dict rows into a run table, creating it / adding new columns as needed."""
        fixed = fixed or {}
        keys: list[str] = list(fixed)
        for r in rows:
            for k in r:
                if k not in keys:
                    keys.append(k)
        existing = self._columns(c, table)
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
                      [[_clean({**fixed, **r}.get(k)) for k in keys] for r in rows])

    @staticmethod
    def _records(c, sql: str, params: Iterable = ()) -> list[dict]:
        return [dict(r) for r in c.execute(sql, tuple(params))]

    # ------------------------------------------------------------ runs
    def save_run(self, result: dict, keep_runs: int = 30) -> int:
        """`result` must be JSON-able (ResultSerializer.to_jsonable). Returns the new run_id."""
        with self._lock, self.conn() as c:
            cur = c.execute(
                "INSERT INTO runs (run_at, data_source, market_date, live_prices, settings, summary, portfolio, trust, report)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (result["run_at"], result.get("data_source"), result.get("market_date"), int(bool(result.get("live_prices"))),
                 *[json.dumps(_get(result, path)) for path in RUN_JSON.values()]))
            run_id = cur.lastrowid
            for table, path in RUN_TABLES.items():
                self._insert_records(c, table, _get(result, path) or [], {"run_id": run_id})
            if keep_runs > 0:
                old = [r[0] for r in c.execute("SELECT run_id FROM runs ORDER BY run_id DESC LIMIT -1 OFFSET ?", (keep_runs,))]
                if old:
                    marks = ",".join("?" * len(old))
                    for table in RUN_TABLES:
                        if self._columns(c, table):
                            c.execute(f'DELETE FROM "{table}" WHERE run_id IN ({marks})', old)
                    c.execute(f"DELETE FROM runs WHERE run_id IN ({marks})", old)
        log.info("[DB] saved run %s to %s", run_id, self.path.name)
        return run_id

    def load_run(self, run_id: int | None = None) -> dict | None:
        with self.conn() as c:
            row = c.execute("SELECT * FROM runs WHERE run_id = COALESCE(?, (SELECT MAX(run_id) FROM runs))",
                            (run_id,)).fetchone()
            if not row:
                return None
            row = dict(row)
            result: dict = {"run_id": row["run_id"], "run_at": row["run_at"], "data_source": row["data_source"],
                            "market_date": row["market_date"], "live_prices": bool(row["live_prices"])}
            for col, path in RUN_JSON.items():
                _put(result, path, json.loads(row[col]) if row[col] else None)
            for table, path in RUN_TABLES.items():
                rows = []
                if self._columns(c, table):
                    rows = self._records(c, f'SELECT * FROM "{table}" WHERE run_id = ? ORDER BY rowid', (row["run_id"],))
                    for r in rows:
                        r.pop("run_id", None)
                _put(result, path, rows)
        # booleans come back as 0/1
        for sig in result.get("signals", []):
            for k in ("fresh_breakout", "size_capped"):
                if k in sig and sig[k] is not None:
                    sig[k] = bool(sig[k])
        return result

    def list_runs(self, limit: int = 50) -> list[dict]:
        with self.conn() as c:
            rows = self._records(c, "SELECT run_id, run_at, data_source, market_date, summary, trust FROM runs "
                                    "ORDER BY run_id DESC LIMIT ?", (limit,))
        for r in rows:
            m = json.loads(r.pop("summary") or "{}")
            t = json.loads(r.pop("trust") or "{}")
            r.update(cagr_pct=m.get("cagr_pct"), benchmark_cagr_pct=m.get("benchmark_cagr_pct"),
                     max_drawdown_pct=m.get("max_drawdown_pct"), closed_trades=m.get("closed_trades"),
                     trust_score=t.get("score"))
        return rows

    # ------------------------------------------------------------ universe
    def load_universe(self) -> tuple[list[dict], str | None]:
        with self.conn() as c:
            rows = self._records(c, "SELECT symbol, name, industry, isin, refreshed_at FROM universe ORDER BY symbol")
        refreshed = rows[0]["refreshed_at"] if rows else None
        for r in rows:
            r.pop("refreshed_at")
        return rows, refreshed

    def save_universe(self, rows: list[dict]):
        now = datetime.now().isoformat(timespec="seconds")
        with self._lock, self.conn() as c:
            c.execute("DELETE FROM universe")
            c.executemany("INSERT INTO universe (symbol, name, industry, isin, refreshed_at) VALUES (?, ?, ?, ?, ?)",
                          [(r["symbol"], r["name"], r["industry"], r["isin"], now) for r in rows])

    # ------------------------------------------------------------ prices
    def price_fetched_on(self, source: str, symbols: list[str]) -> dict[str, tuple[str, str, str | None]]:
        """{symbol: (fetched_on, first_date, requested_from)}"""
        with self.conn() as c:
            rows = c.execute(f"SELECT symbol, fetched_on, first_date, requested_from FROM price_meta WHERE source = ? "
                             f"AND symbol IN ({','.join('?' * len(symbols))})", (source, *symbols)).fetchall()
        return {r["symbol"]: (r["fetched_on"], r["first_date"], r["requested_from"]) for r in rows}

    def load_prices(self, source: str, symbols: list[str]) -> pd.DataFrame:
        with self.conn() as c:
            df = pd.read_sql_query(
                f"SELECT symbol AS Symbol, date AS Date, open AS Open, high AS High, low AS Low, close AS Close, "
                f"volume AS Volume FROM prices WHERE source = ? AND symbol IN ({','.join('?' * len(symbols))}) "
                f"ORDER BY symbol, date", c, params=(source, *symbols))
        df["Date"] = pd.to_datetime(df["Date"])
        return df

    def save_prices(self, source: str, symbol: str, df: pd.DataFrame, requested_from: str | None = None):
        """Replace one symbol's history for a source. requested_from = the start date that was asked for."""
        rows = [(source, symbol, d.strftime("%Y-%m-%d"), _clean(o), _clean(h), _clean(lo), _clean(cl), _clean(v))
                for d, o, h, lo, cl, v in zip(pd.to_datetime(df["Date"]), df["Open"], df["High"], df["Low"],
                                              df["Close"], df["Volume"])]
        with self._lock, self.conn() as c:
            c.execute("DELETE FROM prices WHERE source = ? AND symbol = ?", (source, symbol))
            c.executemany("INSERT OR REPLACE INTO prices VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
            c.execute("INSERT OR REPLACE INTO price_meta (source, symbol, fetched_on, first_date, last_date, requested_from)"
                      " VALUES (?, ?, ?, ?, ?, ?)",
                      (source, symbol, date.today().isoformat(), rows[0][2] if rows else None,
                       rows[-1][2] if rows else None, requested_from))

    # ------------------------------------------------------------ orders
    ORDER_COLS = ["time", "mode", "action", "symbol", "qty", "price", "stop_loss", "target", "value",
                  "status", "order_id", "gtt_id", "message"]

    def add_order(self, row: dict) -> int:
        """Returns the new order row id."""
        with self._lock, self.conn() as c:
            cur = c.execute(f"INSERT INTO orders ({', '.join(self.ORDER_COLS)}) VALUES "
                            f"({', '.join('?' * len(self.ORDER_COLS))})", [_clean(row.get(k)) for k in self.ORDER_COLS])
            return cur.lastrowid

    def update_order(self, order_id: int, **fields):
        allowed = {"status", "order_id", "gtt_id", "message", "broker_status", "synced_at"}
        fields = {k: v for k, v in fields.items() if k in allowed}
        if not fields:
            return
        with self._lock, self.conn() as c:
            c.execute(f"UPDATE orders SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?",
                      [*map(_clean, fields.values()), order_id])

    def orders(self, limit: int = 1000) -> list[dict]:
        with self.conn() as c:
            return self._records(c, "SELECT * FROM orders ORDER BY time DESC, id DESC LIMIT ?", (limit,))

    # ------------------------------------------------------------ tool positions
    TOOL_COLS = ["symbol", "qty", "plan_price", "fill_price", "stop_loss", "target", "gtt_id", "entry_order_id",
                 "exit_order_id", "buy_order_row", "sell_order_row", "status", "exit_price", "exit_reason", "pnl",
                 "note", "outside_qty", "created_at", "opened_at", "closed_at", "updated_at"]

    def add_tool_position(self, row: dict) -> int:
        cols = [k for k in self.TOOL_COLS if k in row]
        with self._lock, self.conn() as c:
            cur = c.execute(f"INSERT INTO tool_positions ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                            [_clean(row[k]) for k in cols])
            return cur.lastrowid

    def update_tool_position(self, position_id: int, **fields):
        fields = {k: v for k, v in fields.items() if k in self.TOOL_COLS}
        if fields:
            with self._lock, self.conn() as c:
                c.execute(f"UPDATE tool_positions SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?",
                          [*map(_clean, fields.values()), position_id])

    def tool_positions(self) -> list[dict]:
        with self.conn() as c:
            return self._records(c, "SELECT * FROM tool_positions ORDER BY id DESC")

    # ------------------------------------------------------------ key / value
    def kv_get(self, key: str) -> tuple[str | None, str | None]:
        with self.conn() as c:
            r = c.execute("SELECT value, updated_at FROM kv WHERE key = ?", (key,)).fetchone()
        return (r["value"], r["updated_at"]) if r else (None, None)

    def kv_set(self, key: str, value: str):
        with self._lock, self.conn() as c:
            c.execute("INSERT OR REPLACE INTO kv VALUES (?, ?, ?)", (key, value, datetime.now().isoformat(timespec="seconds")))

    # ------------------------------------------------------------ info
    def stats(self) -> dict:
        with self.conn() as c:
            count = lambda t: c.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] if self._columns(c, t) else 0  # noqa: E731
            return {"path": str(self.path), "size_mb": round(self.path.stat().st_size / 1e6, 2),
                    "runs": count("runs"), "orders": count("orders"), "tool_positions": count("tool_positions"),
                    "price_rows": count("prices"),
                    "universe": count("universe")}
