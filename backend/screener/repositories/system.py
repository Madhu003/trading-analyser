"""Small key/value store, web-push subscriptions and database statistics."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.dialects.sqlite import insert as upsert

from ..constants import IST
from ..db import KeyValue, Order, Price, PushSubscription, Run, ToolPosition, UniverseStock
from .base import Repository


def _now() -> str:
    return datetime.now(IST).isoformat(timespec="seconds")


class KeyValueRepository(Repository):
    def get(self, key: str) -> tuple[str | None, str | None]:
        """(value, updated_at)"""
        with self.db.conn() as c:
            r = c.execute(select(KeyValue.value, KeyValue.updated_at).where(KeyValue.key == key)).first()
        return (r.value, r.updated_at) if r else (None, None)

    def set(self, key: str, value: str) -> None:
        stmt = upsert(KeyValue).values(key=key, value=value, updated_at=_now())
        with self.db.conn() as c:
            c.execute(stmt.on_conflict_do_update(index_elements=["key"],
                                                 set_={"value": stmt.excluded.value, "updated_at": stmt.excluded.updated_at}))

    def delete(self, key: str) -> None:
        with self.db.conn() as c:
            c.execute(delete(KeyValue).where(KeyValue.key == key))

    def claim(self, key: str, value: str) -> bool:
        """Set key to value unless it already holds it. True only for the one caller that changed it (atomic)."""
        stmt = upsert(KeyValue).values(key=key, value=value, updated_at=_now())
        stmt = stmt.on_conflict_do_update(
            index_elements=["key"], set_={"value": stmt.excluded.value, "updated_at": stmt.excluded.updated_at},
            where=or_(KeyValue.value.is_(None), KeyValue.value != stmt.excluded.value)).returning(KeyValue.key)
        with self.db.conn() as c:
            return c.execute(stmt).first() is not None


class PushSubscriptionRepository(Repository):
    """Web-push subscriptions (one per browser / installed app)."""

    def upsert(self, endpoint: str, p256dh: str, auth: str, email: str, user_agent: str) -> None:
        stmt = upsert(PushSubscription).values(endpoint=endpoint, p256dh=p256dh, auth=auth, email=email,
                                               user_agent=user_agent, created_at=_now())
        with self.db.conn() as c:
            c.execute(stmt.on_conflict_do_update(index_elements=["endpoint"], set_={
                k: stmt.excluded[k] for k in ("p256dh", "auth", "email", "user_agent")}))

    def delete(self, endpoint: str) -> None:
        with self.db.conn() as c:
            c.execute(delete(PushSubscription).where(PushSubscription.endpoint == endpoint))

    def all(self, email: str | None = None) -> list[dict]:
        stmt = select(PushSubscription).order_by(PushSubscription.created_at)
        if email:
            stmt = stmt.where(PushSubscription.email == email)
        with self.db.conn() as c:
            return self.db.records(c, stmt)

    def mark_sent(self, endpoint: str) -> None:
        with self.db.conn() as c:
            c.execute(update(PushSubscription).where(PushSubscription.endpoint == endpoint).values(last_sent_at=_now()))


class StatsRepository(Repository):
    TABLES = {"runs": Run, "orders": Order, "tool_positions": ToolPosition, "price_rows": Price, "universe": UniverseStock}

    def stats(self) -> dict:
        with self.db.conn() as c:
            counts = {name: c.execute(select(func.count()).select_from(m)).scalar() for name, m in self.TABLES.items()}
        return {"path": self.db.host, "size_mb": round(self.db.size_bytes() / 1e6, 2), **counts}
