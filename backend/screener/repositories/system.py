"""Small key/value store (today's Upstox token) and database statistics."""
from __future__ import annotations

from datetime import datetime

from ..constants import IST
from .base import Repository


class KeyValueRepository(Repository):
    def get(self, key: str) -> tuple[str | None, str | None]:
        """(value, updated_at)"""
        with self.db.conn() as c:
            r = c.execute("SELECT value, updated_at FROM kv WHERE key = %s", (key,)).fetchone()
        return (r["value"], r["updated_at"]) if r else (None, None)

    def set(self, key: str, value: str) -> None:
        with self.db.conn() as c:
            c.execute("INSERT INTO kv (key, value, updated_at) VALUES (%s, %s, %s) ON CONFLICT (key) DO UPDATE "
                      "SET value = EXCLUDED.value, updated_at = EXCLUDED.updated_at",
                      (key, value, datetime.now(IST).isoformat(timespec="seconds")))

    def delete(self, key: str) -> None:
        with self.db.conn() as c:
            c.execute("DELETE FROM kv WHERE key = %s", (key,))


class StatsRepository(Repository):
    TABLES = {"runs": "runs", "orders": "orders", "tool_positions": "tool_positions", "price_rows": "prices",
              "universe": "universe"}

    def stats(self) -> dict:
        db = self.db
        counts = ", ".join(f"(SELECT COUNT(*) FROM {t}) AS {name}" for name, t in self.TABLES.items())
        with db.conn() as c:
            row = c.execute(f"SELECT {counts}, (SELECT COALESCE(SUM(pg_total_relation_size(c.oid)), 0) FROM pg_class c "
                            f"JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = %s AND c.relkind = 'r')"
                            f" AS bytes", (db.schema,)).fetchone()
        size = row.pop("bytes")
        return {"path": f"{db.host} / {db.schema}", "size_mb": round(float(size) / 1e6, 2), **row}
