"""
One-time copy of the old local SQLite database (backend/db/trading.sqlite3) into Supabase.

    .venv/bin/python -m scripts.migrate_sqlite            # refuses if Supabase already has data
    .venv/bin/python -m scripts.migrate_sqlite --replace  # wipe the Supabase tables first

Copies every table: prices, price_meta, universe, runs (+ their result tables), orders,
tool_positions and kv. Row ids are kept, so order / position references stay valid.
The SQLite file is only read, never changed — keep it as a backup.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from pathlib import Path

from screener.constants import Paths
from screener.db import RUN_SECTION_TABLES, json_safe, to_json
from screener.repositories import Repositories
from screener.settings import BACKEND_DIR, Settings

SQLITE_FILE = BACKEND_DIR / Paths.LEGACY_SQLITE
PLAIN_TABLES = ("universe", "price_meta", "orders", "tool_positions", "kv")   # same columns in both databases
RUN_JSON_COLUMNS = ("settings", "summary", "portfolio", "trust", "report")
IDENTITY = {"runs": "run_id", "orders": "id", "tool_positions": "id"}


def columns(src: sqlite3.Connection, table: str) -> list[str]:
    return [r[1] for r in src.execute(f'PRAGMA table_info("{table}")')]


def copy_rows(dst, table: str, cols: list[str], rows) -> int:
    n = 0
    with dst.cursor().copy(f'COPY {table} ({", ".join(cols)}) FROM STDIN') as copy:
        for row in rows:
            copy.write_row(tuple(row))
            n += 1
    return n


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sqlite", default=str(SQLITE_FILE))
    ap.add_argument("--replace", action="store_true", help="delete existing Supabase data first")
    a = ap.parse_args()

    src_file = Path(a.sqlite)
    if not src_file.exists():
        sys.exit(f"No SQLite database at {src_file}")
    src = sqlite3.connect(f"file:{src_file}?mode=ro", uri=True)
    settings = Settings.load()
    db = Repositories.for_schema(settings.db_schema).db
    print(f"SQLite {src_file}  ->  Supabase {db.host} / schema {db.schema}")

    with db.conn() as dst:
        existing = dst.execute("SELECT (SELECT COUNT(*) FROM runs) + (SELECT COUNT(*) FROM orders) + "
                               "(SELECT COUNT(*) FROM prices) + (SELECT COUNT(*) FROM tool_positions) AS n").fetchone()["n"]
        if existing and not a.replace:
            sys.exit("Supabase already has data — rerun with --replace to overwrite it")
        if a.replace:
            dst.execute(f"TRUNCATE prices, price_meta, universe, runs, {', '.join(RUN_SECTION_TABLES)}, "
                        f"orders, tool_positions, kv RESTART IDENTITY")

        t0 = time.time()
        # prices — the big one
        n = copy_rows(dst, "prices", ["source", "symbol", "date", "open", "high", "low", "close", "volume"],
                      src.execute("SELECT source, symbol, date, open, high, low, close, volume FROM prices"))
        print(f"  prices          {n:>8} rows")

        for table in PLAIN_TABLES:
            cols = columns(src, table)
            if not cols:
                continue
            n = copy_rows(dst, table, cols, src.execute(f'SELECT {", ".join(cols)} FROM "{table}"'))
            print(f"  {table:<15} {n:>8} rows")

        # runs: JSON text -> json columns
        runs = src.execute("SELECT run_id, run_at, data_source, market_date, live_prices, "
                           f"{', '.join(RUN_JSON_COLUMNS)} FROM runs ORDER BY run_id").fetchall()
        for r in runs:
            dst.execute(f"INSERT INTO runs (run_id, run_at, data_source, market_date, live_prices, "
                        f"{', '.join(RUN_JSON_COLUMNS)}) VALUES ({', '.join(['%s'] * (5 + len(RUN_JSON_COLUMNS)))})",
                        (*r[:4], bool(r[4]), *[to_json(json.loads(v)) if v else None for v in r[5:]]))
        print(f"  runs            {len(runs):>8} rows")

        # per-run result tables: every column of a row -> one json document, in the original order
        for table in RUN_SECTION_TABLES:
            cols = columns(src, table)
            if not cols:
                continue
            seq: dict[int, int] = {}

            def rows():
                for rec in src.execute(f'SELECT * FROM "{table}" ORDER BY run_id, rowid'):
                    d = dict(zip(cols, rec))
                    rid = d.pop("run_id")
                    seq[rid] = seq.get(rid, -1) + 1
                    yield rid, seq[rid], json.dumps(json_safe(d))

            n = copy_rows(dst, table, ["run_id", "seq", "data"], rows())
            print(f"  {table:<15} {n:>8} rows")

        # continue numbering after the copied ids
        for table, col in IDENTITY.items():
            dst.execute(f"SELECT setval(pg_get_serial_sequence('{table}', '{col}'), "
                        f"GREATEST((SELECT MAX({col}) FROM {table}), 1), (SELECT MAX({col}) FROM {table}) IS NOT NULL)")
    print(f"done in {time.time() - t0:.1f}s — the SQLite file was not changed (keep it as a backup)")


if __name__ == "__main__":
    main()
