"""Trading tables: the order log, the 52-week tool positions and the EMA option positions."""
from __future__ import annotations

from sqlalchemy import insert, select, update

from ..db import OptionPosition, Order, ToolPosition, clean_value
from .base import Repository


class _Table(Repository):
    MODEL = None
    COLUMNS: list[str] = []

    def add(self, row: dict) -> int:
        values = {k: clean_value(row[k]) for k in self.COLUMNS if k in row}
        with self.db.conn() as c:
            return c.execute(insert(self.MODEL).values(**values).returning(self.MODEL.id)).scalar_one()

    def update(self, row_id: int, **fields) -> None:
        fields = {k: clean_value(v) for k, v in fields.items() if k in self.UPDATABLE}
        if fields:
            with self.db.conn() as c:
                c.execute(update(self.MODEL).where(self.MODEL.id == row_id).values(**fields))

    @property
    def UPDATABLE(self):
        return set(self.COLUMNS)


class OrderRepository(_Table):
    MODEL = Order
    COLUMNS = ["time", "mode", "action", "symbol", "qty", "price", "stop_loss", "target", "value",
               "status", "order_id", "gtt_id", "message", "strategy"]
    UPDATABLE = {"status", "order_id", "gtt_id", "message", "broker_status", "synced_at"}

    def add(self, row: dict) -> int:
        """Returns the new order row id."""
        return super().add({**row, "strategy": row.get("strategy") or "52w"})

    def all(self, limit: int = 1000) -> list[dict]:
        """Newest first."""
        with self.db.conn() as c:
            return self.db.records(c, select(Order).order_by(Order.time.desc(), Order.id.desc()).limit(limit))


class ToolPositionRepository(_Table):
    MODEL = ToolPosition
    COLUMNS = ["symbol", "qty", "plan_price", "fill_price", "stop_loss", "target", "gtt_id", "entry_order_id",
               "exit_order_id", "buy_order_row", "sell_order_row", "status", "exit_price", "exit_reason", "pnl",
               "note", "outside_qty", "created_at", "opened_at", "closed_at", "updated_at", "strategy"]

    def all(self) -> list[dict]:
        """Newest first."""
        with self.db.conn() as c:
            return self.db.records(c, select(ToolPosition).order_by(ToolPosition.id.desc()))


class OptionPositionRepository(_Table):
    """Options bought from the 9/21 EMA signal (kept apart from the 52-week tool portfolio)."""

    MODEL = OptionPosition
    COLUMNS = ["strategy", "underlying", "instrument_key", "trading_symbol", "option_type", "strike", "expiry", "lot_size",
               "lots", "qty", "product", "signal", "signal_time", "limit_price", "entry_price", "exit_price",
               "entry_order_id", "exit_order_id", "entry_order_row", "exit_order_row", "status", "pnl", "charges", "note",
               "created_at", "opened_at", "closed_at", "updated_at"]

    def get(self, position_id: int) -> dict | None:
        with self.db.conn() as c:
            rows = self.db.records(c, select(OptionPosition).where(OptionPosition.id == position_id))
        return rows[0] if rows else None

    def all(self) -> list[dict]:
        with self.db.conn() as c:
            return self.db.records(c, select(OptionPosition).order_by(OptionPosition.id.desc()))
