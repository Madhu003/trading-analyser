"""Bookkeeping: entries added by hand, and the storage manager (what takes space, deleting it)."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import String, cast, delete, func, insert, select, update

from ..constants import IST
from ..db import SECTIONS, Base, JournalEntry, KeyValue, Price, PriceMeta, Run, WealthItem, clean_value
from .base import Repository


class JournalRepository(Repository):
    COLUMNS = ["date", "strategy", "kind", "symbol", "side", "qty", "entry_price", "exit_price", "charges", "amount", "note"]

    def add(self, row: dict) -> int:
        values = {k: clean_value(row.get(k)) for k in self.COLUMNS}
        values["created_at"] = datetime.now(IST).isoformat(timespec="seconds")
        with self.db.conn() as c:
            return c.execute(insert(JournalEntry).values(**values).returning(JournalEntry.id)).scalar_one()

    def delete(self, entry_id: int) -> bool:
        with self.db.conn() as c:
            return c.execute(delete(JournalEntry).where(JournalEntry.id == entry_id).returning(JournalEntry.id)).first() is not None

    def all(self) -> list[dict]:
        with self.db.conn() as c:
            return self.db.records(c, select(JournalEntry).order_by(JournalEntry.date.desc(), JournalEntry.id.desc()))


class WealthRepository(Repository):
    """Family wealth entries (equity / debt / mutual funds per person)."""
    COLUMNS = ["owner", "category", "name", "invested", "value", "note"]

    def all(self) -> list[dict]:
        with self.db.conn() as c:
            return self.db.records(c, select(WealthItem).order_by(WealthItem.owner, WealthItem.category, WealthItem.value.desc()))

    def add(self, row: dict) -> int:
        values = {k: row.get(k) for k in self.COLUMNS}
        values["updated_at"] = datetime.now(IST).isoformat(timespec="seconds")
        with self.db.conn() as c:
            return c.execute(insert(WealthItem).values(**values).returning(WealthItem.id)).scalar_one()

    def update(self, item_id: int, row: dict) -> bool:
        values = {k: row.get(k) for k in self.COLUMNS}
        values["updated_at"] = datetime.now(IST).isoformat(timespec="seconds")
        with self.db.conn() as c:
            return c.execute(update(WealthItem).where(WealthItem.id == item_id).values(**values).returning(WealthItem.id)).first() is not None

    def delete(self, item_id: int) -> bool:
        with self.db.conn() as c:
            return c.execute(delete(WealthItem).where(WealthItem.id == item_id).returning(WealthItem.id)).first() is not None

    def count_for(self, owner: str) -> int:
        with self.db.conn() as c:
            return int(c.execute(select(func.count()).select_from(WealthItem).where(WealthItem.owner == owner)).scalar() or 0)

    def rename_owner(self, old: str, new: str) -> None:
        with self.db.conn() as c:
            c.execute(update(WealthItem).where(WealthItem.owner == old).values(owner=new))


class StorageRepository(Repository):
    """Sizes of the big data groups and deleting them (VACUUM gives the space back to the disk)."""

    GROUPS = {
        "runs": ("runs", *SECTIONS),
        "prices": ("prices", "price_meta"),
    }

    def _payload(self, c, table: str) -> int:
        """Bytes of data in a table (sum of every column's length) — SQLite has no per-table size."""
        cols = Base.metadata.tables[table].columns
        total = c.execute(select(func.coalesce(func.sum(sum(
            func.coalesce(func.length(cast(col, String)), 0) for col in cols)), 0))).scalar()
        n = c.execute(select(func.count()).select_from(Base.metadata.tables[table])).scalar()
        return int(total or 0) + 24 * int(n or 0)     # + per-row overhead

    def sizes(self) -> dict[str, dict]:
        with self.db.conn() as c:
            payload = {t: self._payload(c, t) for t in Base.metadata.tables}
            counts = {
                "runs": c.execute(select(func.count()).select_from(Run)).scalar(),
                "prices": c.execute(select(func.count()).select_from(Price)).scalar(),
                "symbols": c.execute(select(func.count(func.distinct(PriceMeta.symbol)))).scalar(),
                "ema": c.execute(select(func.coalesce(func.length(KeyValue.value), 0)).where(KeyValue.key == "ema_last_backtest")).scalar() or 0,
            }
        # share the real file size out in proportion to each table's data (indexes and free pages included)
        file_bytes = self.db.size_bytes()
        scale = file_bytes / max(1, sum(payload.values()))
        return {"tables": {t: int(b * scale) for t, b in payload.items()}, "counts": counts, "file_bytes": file_bytes}

    def delete_runs(self, keep_latest: bool = False) -> int:
        with self.db.conn() as c:
            ids = [r for (r,) in c.execute(select(Run.run_id).order_by(Run.run_id.desc()))]
            gone = ids[1:] if keep_latest else ids
            if gone:
                for model in SECTIONS.values():
                    c.execute(delete(model).where(model.run_id.in_(gone)))
                c.execute(delete(Run).where(Run.run_id.in_(gone)))
        self.db.vacuum()
        return len(gone)

    def delete_run(self, run_id: int) -> bool:
        with self.db.conn() as c:
            for model in SECTIONS.values():
                c.execute(delete(model).where(model.run_id == run_id))
            gone = c.execute(delete(Run).where(Run.run_id == run_id).returning(Run.run_id)).first() is not None
        if gone:
            self.db.vacuum()
        return gone

    def delete_prices(self) -> int:
        with self.db.conn() as c:
            n = c.execute(select(func.count()).select_from(Price)).scalar()
            c.execute(delete(Price))
            c.execute(delete(PriceMeta))
        self.db.vacuum()
        return int(n)
