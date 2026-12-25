"""
Database — every piece of app data lives in one SQLite file, used through SQLAlchemy.

    backend/db/app.sqlite3          (DB_PATH in backend/.env to put it elsewhere)

Tables (SQLAlchemy models below)
  prices          daily OHLCV per (source, symbol, date) — the market-data cache
  price_meta      when each (source, symbol) was last downloaded
  universe        NIFTY 100 constituents (symbol, name, industry, isin)
  runs            one row per 52-week screen + backtest run (settings, summaries, report as JSON)
  signals         buy candidates of a run          ┐
  ledger          every backtest trade of a run    │ one row per item: (run_id, seq, data json)
  equity_curve    daily equity / benchmark / DD    │ deleted with their run
  monthly_returns, yearly, exit_breakdown, per_symbol ┘
  orders          every order sent to Upstox + the broker's latest status (sync)
  tool_positions  52-week positions opened from this app (kept apart from shares bought directly in Upstox)
  option_positions  NIFTY options bought from the 9/21 EMA signal
  journal         bookkeeping entries added by hand (manual trades, charges, deposits, withdrawals)
  push_subscriptions  browsers / phones that get push notifications
  kv              small key/values (today's Upstox token, the latest EMA backtest, reminder log)

SQLite runs in WAL mode (readers never block the writer) with foreign keys on. Tests use a throwaway
file per "schema" name (Database.open("test_xxx")), deleted afterwards.
All queries live in screener/repositories/ — this module owns the engine and the models.
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
import tempfile
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy import (
    JSON, Boolean, Float, ForeignKey, Integer, String, Text, create_engine, event, select,
)
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from .constants import DEFAULT_DB_SCHEMA, LOGGER_NAME, Env

log = logging.getLogger(LOGGER_NAME)

SCHEMA_NAME = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_FILE = BACKEND_DIR / "db" / "app.sqlite3"

# per-run result tables (rows stored as JSON so every column and type comes back exactly)
RUN_SECTION_TABLES = ("signals", "ledger", "equity_curve", "monthly_returns", "yearly", "exit_breakdown", "per_symbol")


# ─────────────────────────────────────────────────────────────── models
class Base(DeclarativeBase):
    pass


class Price(Base):
    __tablename__ = "prices"
    source: Mapped[str] = mapped_column(String, primary_key=True)
    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    date: Mapped[str] = mapped_column(String, primary_key=True)
    open: Mapped[float | None] = mapped_column(Float)
    high: Mapped[float | None] = mapped_column(Float)
    low: Mapped[float | None] = mapped_column(Float)
    close: Mapped[float | None] = mapped_column(Float)
    volume: Mapped[float | None] = mapped_column(Float)


class PriceMeta(Base):
    __tablename__ = "price_meta"
    source: Mapped[str] = mapped_column(String, primary_key=True)
    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    fetched_on: Mapped[str] = mapped_column(String)
    first_date: Mapped[str | None] = mapped_column(String)
    last_date: Mapped[str | None] = mapped_column(String)
    requested_from: Mapped[str | None] = mapped_column(String)


class UniverseStock(Base):
    __tablename__ = "universe"
    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str | None] = mapped_column(String)
    industry: Mapped[str | None] = mapped_column(String)
    isin: Mapped[str | None] = mapped_column(String)
    refreshed_at: Mapped[str | None] = mapped_column(String)


class Run(Base):
    __tablename__ = "runs"
    run_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_at: Mapped[str] = mapped_column(String)
    data_source: Mapped[str | None] = mapped_column(String)
    market_date: Mapped[str | None] = mapped_column(String)
    live_prices: Mapped[bool | None] = mapped_column(Boolean)
    settings: Mapped[Any] = mapped_column(JSON)
    summary: Mapped[Any] = mapped_column(JSON)
    portfolio: Mapped[Any] = mapped_column(JSON)
    trust: Mapped[Any] = mapped_column(JSON)
    report: Mapped[Any] = mapped_column(JSON)


def _section_model(table: str):
    return type(f"Section_{table}", (Base,), {
        "__tablename__": table,
        "run_id": mapped_column(Integer, ForeignKey("runs.run_id", ondelete="CASCADE"), primary_key=True),
        "seq": mapped_column(Integer, primary_key=True),
        "data": mapped_column(JSON, nullable=False),
        "__annotations__": {"run_id": Mapped[int], "seq": Mapped[int], "data": Mapped[Any]},
    })


SECTIONS = {t: _section_model(t) for t in RUN_SECTION_TABLES}


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    time: Mapped[str] = mapped_column(String, index=True)
    mode: Mapped[str | None] = mapped_column(String)
    action: Mapped[str | None] = mapped_column(String)
    symbol: Mapped[str | None] = mapped_column(String, index=True)
    qty: Mapped[int | None] = mapped_column(Integer)
    price: Mapped[float | None] = mapped_column(Float)
    stop_loss: Mapped[float | None] = mapped_column(Float)
    target: Mapped[float | None] = mapped_column(Float)
    value: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str | None] = mapped_column(String)
    order_id: Mapped[str | None] = mapped_column(String)
    gtt_id: Mapped[str | None] = mapped_column(String)
    message: Mapped[str | None] = mapped_column(Text)
    broker_status: Mapped[str | None] = mapped_column(String)
    synced_at: Mapped[str | None] = mapped_column(String)
    strategy: Mapped[str | None] = mapped_column(String, default="52w")


class KeyValue(Base):
    __tablename__ = "kv"
    key: Mapped[str] = mapped_column(String, primary_key=True)
    value: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[str | None] = mapped_column(String)


class ToolPosition(Base):
    __tablename__ = "tool_positions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String, index=True)
    qty: Mapped[int] = mapped_column(Integer)
    plan_price: Mapped[float | None] = mapped_column(Float)
    fill_price: Mapped[float | None] = mapped_column(Float)
    stop_loss: Mapped[float | None] = mapped_column(Float)
    target: Mapped[float | None] = mapped_column(Float)
    gtt_id: Mapped[str | None] = mapped_column(String)
    entry_order_id: Mapped[str | None] = mapped_column(String)
    exit_order_id: Mapped[str | None] = mapped_column(String)
    buy_order_row: Mapped[int | None] = mapped_column(Integer)
    sell_order_row: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String)
    exit_price: Mapped[float | None] = mapped_column(Float)
    exit_reason: Mapped[str | None] = mapped_column(String)
    pnl: Mapped[float | None] = mapped_column(Float)
    note: Mapped[str | None] = mapped_column(Text)
    outside_qty: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[str | None] = mapped_column(String)
    opened_at: Mapped[str | None] = mapped_column(String)
    closed_at: Mapped[str | None] = mapped_column(String)
    updated_at: Mapped[str | None] = mapped_column(String)
    strategy: Mapped[str | None] = mapped_column(String, default="52w")
    mode: Mapped[str | None] = mapped_column(String, default="live")       # live | paper
    trail_gap: Mapped[float | None] = mapped_column(Float)                 # trailing stop-loss gap (₹ below the peak)
    peak: Mapped[float | None] = mapped_column(Float)                      # highest price since the buy (paper trailing)


class OptionPosition(Base):
    __tablename__ = "option_positions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    strategy: Mapped[str | None] = mapped_column(String, default="ema")
    underlying: Mapped[str | None] = mapped_column(String)
    instrument_key: Mapped[str] = mapped_column(String)
    trading_symbol: Mapped[str] = mapped_column(String)
    option_type: Mapped[str | None] = mapped_column(String)
    strike: Mapped[float | None] = mapped_column(Float)
    expiry: Mapped[str | None] = mapped_column(String)
    lot_size: Mapped[int | None] = mapped_column(Integer)
    lots: Mapped[int | None] = mapped_column(Integer)
    qty: Mapped[int] = mapped_column(Integer)
    product: Mapped[str | None] = mapped_column(String)
    signal: Mapped[str | None] = mapped_column(String)
    signal_time: Mapped[str | None] = mapped_column(String)
    limit_price: Mapped[float | None] = mapped_column(Float)
    entry_price: Mapped[float | None] = mapped_column(Float)
    exit_price: Mapped[float | None] = mapped_column(Float)
    entry_order_id: Mapped[str | None] = mapped_column(String)
    exit_order_id: Mapped[str | None] = mapped_column(String)
    entry_order_row: Mapped[int | None] = mapped_column(Integer)
    exit_order_row: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String)
    pnl: Mapped[float | None] = mapped_column(Float)
    charges: Mapped[float | None] = mapped_column(Float)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str | None] = mapped_column(String)
    opened_at: Mapped[str | None] = mapped_column(String)
    closed_at: Mapped[str | None] = mapped_column(String)
    updated_at: Mapped[str | None] = mapped_column(String)
    mode: Mapped[str | None] = mapped_column(String, default="live")       # live | paper
    segment: Mapped[str | None] = mapped_column(String, default="option")  # option | equity (intraday shares)
    plan_id: Mapped[int | None] = mapped_column(Integer, index=True)        # set when the day-plan autopilot traded it
    exit_wanted: Mapped[str | None] = mapped_column(String)                 # autopilot: why it should be sold (retried)
    peak: Mapped[float | None] = mapped_column(Float)                       # highest price since the buy (trailing stop)


class DayPlan(Base):
    """An intraday autopilot plan for one trading day: budget, stocks, rules. Armed only after a confirmation."""
    __tablename__ = "day_plans"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    date: Mapped[str] = mapped_column(String, index=True)
    system: Mapped[str] = mapped_column(String, default="ema")
    mode: Mapped[str] = mapped_column(String)                 # live | paper, fixed when armed
    status: Mapped[str] = mapped_column(String)               # armed | running | paused | stopped | done
    config: Mapped[str] = mapped_column(Text)                 # JSON PlanConfig
    state: Mapped[str | None] = mapped_column(Text)           # JSON engine state (last candle seen per stock ...)
    created_at: Mapped[str | None] = mapped_column(String)
    ended_at: Mapped[str | None] = mapped_column(String)
    end_reason: Mapped[str | None] = mapped_column(Text)


class PlanEvent(Base):
    """What the autopilot did and why (shown as the plan's activity log)."""
    __tablename__ = "plan_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    plan_id: Mapped[int] = mapped_column(Integer, index=True)
    time: Mapped[str] = mapped_column(String)
    level: Mapped[str] = mapped_column(String, default="info")   # info | trade | warn | error
    symbol: Mapped[str | None] = mapped_column(String)
    message: Mapped[str] = mapped_column(Text)


class JournalEntry(Base):
    __tablename__ = "journal"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    date: Mapped[str] = mapped_column(String, index=True)
    strategy: Mapped[str | None] = mapped_column(String)
    kind: Mapped[str] = mapped_column(String)
    symbol: Mapped[str | None] = mapped_column(String)
    side: Mapped[str | None] = mapped_column(String)
    qty: Mapped[float | None] = mapped_column(Float)
    entry_price: Mapped[float | None] = mapped_column(Float)
    exit_price: Mapped[float | None] = mapped_column(Float)
    charges: Mapped[float | None] = mapped_column(Float)
    amount: Mapped[float | None] = mapped_column(Float)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str | None] = mapped_column(String)


class PushSubscription(Base):
    __tablename__ = "push_subscriptions"
    endpoint: Mapped[str] = mapped_column(String, primary_key=True)
    p256dh: Mapped[str] = mapped_column(String)
    auth: Mapped[str] = mapped_column(String)
    email: Mapped[str | None] = mapped_column(String)
    user_agent: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[str | None] = mapped_column(String)
    last_sent_at: Mapped[str | None] = mapped_column(String)


class WealthItem(Base):
    """One holding on the family wealth dashboard, typed in by hand: whose, what kind, how much."""
    __tablename__ = "wealth_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner: Mapped[str] = mapped_column(String, index=True)
    category: Mapped[str] = mapped_column(String)        # equity | debt | mf
    name: Mapped[str] = mapped_column(String)
    invested: Mapped[float | None] = mapped_column(Float)
    value: Mapped[float] = mapped_column(Float)
    note: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[str | None] = mapped_column(String)


APP_TABLES = tuple(Base.metadata.tables)


# ─────────────────────────────────────────────────────────────── value helpers
def clean_value(v: Any) -> Any:
    """Python value -> something the database driver can store."""
    if v is None:
        return None
    if isinstance(v, float) and v != v:
        return None
    if isinstance(v, (pd.Timestamp, datetime, date)):
        return v.isoformat()[:10] if isinstance(v, (pd.Timestamp, date)) and not isinstance(v, datetime) else str(v)
    if hasattr(v, "item"):  # numpy scalar
        return v.item()
    return v


def json_safe(v: Any) -> Any:
    """NaN / inf -> None anywhere inside v (JSON has no NaN)."""
    if isinstance(v, float):
        return None if math.isnan(v) or math.isinf(v) else v
    if isinstance(v, dict):
        return {k: json_safe(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [json_safe(x) for x in v]
    return v


def rows(result) -> list[dict]:
    """SQLAlchemy result -> list of plain dicts."""
    return [dict(r._mapping) for r in result]


# ─────────────────────────────────────────────────────────────── engine
def db_file(schema: str) -> Path:
    """The SQLite file for a schema name: the app's file, or a throwaway one (tests)."""
    if schema == DEFAULT_DB_SCHEMA:
        return Path(os.getenv(Env.DB_PATH) or DEFAULT_DB_FILE).expanduser()
    return Path(tempfile.gettempdir()) / f"trading-{schema}.sqlite3"


class Database:
    """One SQLAlchemy engine per SQLite file; Database.open() shares it."""

    _instances: dict[str, "Database"] = {}

    @classmethod
    def open(cls, schema: str | None = None, url: str | None = None) -> "Database":
        from . import settings  # noqa: F401  (loads backend/.env)

        schema = schema or os.getenv(Env.DB_SCHEMA) or DEFAULT_DB_SCHEMA
        if schema not in cls._instances:
            cls._instances[schema] = cls(schema)
        return cls._instances[schema]

    def __init__(self, schema: str = DEFAULT_DB_SCHEMA):
        if not SCHEMA_NAME.match(schema):
            raise ValueError(f"Invalid database schema name: {schema!r}")
        self.schema = schema
        self.path = db_file(schema)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.host = str(self.path)
        self.engine: Engine = create_engine(f"sqlite:///{self.path}", connect_args={"timeout": 30})

        @event.listens_for(self.engine, "connect")
        def _pragmas(dbapi_conn, _record):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")      # readers don't block the writer
            cur.execute("PRAGMA synchronous=NORMAL")    # safe with WAL, much faster
            cur.execute("PRAGMA foreign_keys=ON")       # a run's result rows go with it
            cur.execute("PRAGMA busy_timeout=30000")
            cur.close()

        Base.metadata.create_all(self.engine)
        self._add_missing_columns()
        log.info("[DB] SQLite %s", self.path)

    def _add_missing_columns(self) -> None:
        """create_all() makes new tables but never changes old ones: add columns a model gained since."""
        from sqlalchemy import inspect

        insp = inspect(self.engine)
        with self.engine.begin() as c:
            for table in Base.metadata.sorted_tables:
                have = {col["name"] for col in insp.get_columns(table.name)}
                for col in table.columns:
                    if col.name in have or col.primary_key:
                        continue
                    ddl = f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {col.type.compile(self.engine.dialect)}'
                    default = getattr(col.default, "arg", None)
                    if isinstance(default, (str, int, float)):
                        ddl += f" DEFAULT '{default}'" if isinstance(default, str) else f" DEFAULT {default}"
                    c.exec_driver_sql(ddl)
                    log.info("[DB] added column %s.%s", table.name, col.name)

    @contextmanager
    def conn(self):
        """A connection inside one transaction (commit on success, rollback on error)."""
        with self.engine.begin() as c:
            yield c

    def vacuum(self, tables=None) -> None:
        """Give the space of deleted rows back to the disk (SQLite vacuums the whole file)."""
        with self.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
            c.exec_driver_sql("VACUUM")
            c.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")   # move it out of the -wal file too

    def size_bytes(self) -> int:
        return sum(p.stat().st_size for p in (self.path, Path(f"{self.path}-wal")) if p.exists())

    def close(self) -> None:
        self.engine.dispose()

    def drop_schema(self) -> None:
        """Delete this database file (tests use it on their throwaway file)."""
        self.close()
        for suffix in ("", "-wal", "-shm"):
            Path(f"{self.path}{suffix}").unlink(missing_ok=True)
        Database._instances = {k: v for k, v in Database._instances.items() if v is not self}

    @staticmethod
    def records(c: Connection, stmt) -> list[dict]:
        return rows(c.execute(stmt))


__all__ = ["Base", "Database", "Price", "PriceMeta", "UniverseStock", "Run", "SECTIONS", "Order", "KeyValue",
           "ToolPosition", "OptionPosition", "JournalEntry", "PushSubscription", "WealthItem", "RUN_SECTION_TABLES", "APP_TABLES",
           "clean_value", "json_safe", "rows", "select", "json"]
