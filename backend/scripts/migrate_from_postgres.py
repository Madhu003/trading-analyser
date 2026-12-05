"""
One-time copy of the old Supabase (Postgres) database into the app's SQLite file.

    .venv/bin/python -m scripts.migrate_from_postgres            # refuses if the SQLite file already has data
    .venv/bin/python -m scripts.migrate_from_postgres --replace  # empty the SQLite tables first
    .venv/bin/python -m scripts.migrate_from_postgres --source "postgresql://…"   (default: DATABASE_URL in .env)

Copies every table the app uses (prices, runs and their results, orders, positions, books, push
subscriptions, kv …), keeping row ids so references between tables stay valid, then checks that every
table has the same number of rows in both. Supabase is only read, never changed — it stays as a backup.
"""
from __future__ import annotations

import argparse
import os
import sys
import time

from sqlalchemy import delete, func, insert, select

from screener.constants import DEFAULT_DB_SCHEMA, Env
from screener.db import Base, Database
from screener.settings import BACKEND_DIR  # noqa: F401  (loads backend/.env)

CHUNK = 20_000
# parents before children (run result tables reference runs)
ORDER = ["universe", "price_meta", "prices", "runs", "signals", "ledger", "equity_curve", "monthly_returns", "yearly",
         "exit_breakdown", "per_symbol", "orders", "tool_positions", "option_positions", "journal", "push_subscriptions", "kv"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", default=os.getenv(Env.DATABASE_URL, ""), help="Postgres URL (default: DATABASE_URL)")
    ap.add_argument("--schema", default=DEFAULT_DB_SCHEMA, help="Postgres schema to read (default: trading)")
    ap.add_argument("--replace", action="store_true", help="empty the SQLite tables first")
    a = ap.parse_args(argv)
    if not a.source.startswith("postgres"):
        print("✗ No Postgres source: set DATABASE_URL in backend/.env or pass --source")
        return 1

    import psycopg
    from psycopg.rows import dict_row

    db = Database.open()
    tables = [t for t in ORDER if t in Base.metadata.tables]
    with db.conn() as c:
        existing = {t: c.execute(select(func.count()).select_from(Base.metadata.tables[t])).scalar() for t in tables}
    if any(existing.values()) and not a.replace:
        print(f"✗ {db.path} already has data ({sum(existing.values())} rows). Use --replace to overwrite it.")
        return 1

    print(f"Supabase schema '{a.schema}'  →  {db.path}")
    src = psycopg.connect(a.source, row_factory=dict_row, connect_timeout=20)
    src.execute(f'SET search_path TO "{a.schema}"')
    pg_tables = {r["table_name"] for r in src.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = %s", (a.schema,))}

    if a.replace:
        with db.conn() as c:
            for t in reversed(tables):
                c.execute(delete(Base.metadata.tables[t]))

    counts = {}
    for t in tables:
        table = Base.metadata.tables[t]
        if t not in pg_tables:
            print(f"  {t:<20} not in Supabase — skipped")
            counts[t] = 0
            continue
        pg_cols = {r["column_name"] for r in src.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_schema = %s AND table_name = %s", (a.schema, t))}
        cols = [c.name for c in table.columns if c.name in pg_cols]
        started, n = time.time(), 0
        with src.cursor(name=f"read_{t}") as cur:          # server-side cursor: streams big tables
            cur.execute(f'SELECT {", ".join(f"{c}" for c in cols)} FROM "{t}"')
            while batch := cur.fetchmany(CHUNK):
                with db.conn() as c:
                    c.execute(insert(table), [dict(r) for r in batch])
                n += len(batch)
        counts[t] = src.execute(f'SELECT COUNT(*) AS n FROM "{t}"').fetchone()["n"]
        print(f"  {t:<20} {n:>8,} rows  ({time.time() - started:.1f}s)")
    src.close()

    with db.conn() as c:
        got = {t: c.execute(select(func.count()).select_from(Base.metadata.tables[t])).scalar() for t in tables}
    bad = {t: (counts[t], got[t]) for t in tables if counts[t] != got[t]}
    db.vacuum()
    if bad:
        print("✗ Row counts differ (Supabase, SQLite):", bad)
        return 1
    print(f"✓ All {len(tables)} tables match — {sum(got.values()):,} rows, file {db.size_bytes() / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
