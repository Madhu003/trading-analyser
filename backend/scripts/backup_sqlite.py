"""
Consistent copy of the app's SQLite database (safe while the API is running), keeping the last N.

    .venv/bin/python -m scripts.backup_sqlite            # -> backend/db/backups/app-YYYYMMDD-HHMM.sqlite3
    .venv/bin/python -m scripts.backup_sqlite --keep 14

On the Lightsail server a daily cron job runs this (deploy-lightsail.sh setup-sqlite installs it).
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import datetime

from screener.db import Database


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", type=int, default=7, help="backups to keep (default 7)")
    a = ap.parse_args(argv)
    db = Database.open()
    folder = db.path.parent / "backups"
    folder.mkdir(exist_ok=True)
    target = folder / f"{db.path.stem}-{datetime.now():%Y%m%d-%H%M}.sqlite3"
    src, dst = sqlite3.connect(db.path), sqlite3.connect(target)
    with dst:
        src.backup(dst)          # SQLite's online backup: a consistent snapshot, even with writers
    src.close()
    dst.close()
    old = sorted(folder.glob(f"{db.path.stem}-*.sqlite3"))[:-a.keep] if a.keep > 0 else []
    for f in old:
        f.unlink()
    print(f"backup {target} ({target.stat().st_size / 1e6:.1f} MB), removed {len(old)} old")
    return 0


if __name__ == "__main__":
    sys.exit(main())
