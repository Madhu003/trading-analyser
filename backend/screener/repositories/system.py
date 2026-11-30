"""Small key/value store (today's Upstox token) and database statistics."""
from __future__ import annotations

from datetime import datetime

from ..constants import IST

from .base import Repository


class KeyValueRepository(Repository):
    def get(self, key: str) -> tuple[str | None, str | None]:
        """(value, updated_at)"""
        with self.db.conn() as c:
            r = c.execute("SELECT value, updated_at FROM kv WHERE key = ?", (key,)).fetchone()
        return (r["value"], r["updated_at"]) if r else (None, None)

    def set(self, key: str, value: str) -> None:
        with self.db.lock, self.db.conn() as c:
            c.execute("INSERT OR REPLACE INTO kv VALUES (?, ?, ?)", (key, value, datetime.now(IST).isoformat(timespec="seconds")))


    def delete(self, key: str) -> None:
        with self.db.lock, self.db.conn() as c:
            c.execute("DELETE FROM kv WHERE key = ?", (key,))


class StatsRepository(Repository):
    TABLES = {"runs": "runs", "orders": "orders", "tool_positions": "tool_positions", "price_rows": "prices",
              "universe": "universe"}

    def stats(self) -> dict:
        db = self.db
        with db.conn() as c:
            counts = {name: (c.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] if db.columns(c, t) else 0)
                      for name, t in self.TABLES.items()}
        return {"path": str(db.path), "size_mb": round(db.path.stat().st_size / 1e6, 2), **counts}
