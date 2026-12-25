"""Trading tables: the order log, the 52-week tool positions and the EMA option positions."""
from __future__ import annotations

from sqlalchemy import func, insert, select, update

from ..db import DayPlan, OptionPosition, Order, PlanEvent, ToolPosition, clean_value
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

    def all(self, limit: int = 1000, mode: str | None = None) -> list[dict]:
        """Newest first. mode = live | paper filters (None = every order)."""
        stmt = select(Order).order_by(Order.time.desc(), Order.id.desc()).limit(limit)
        if mode:
            stmt = stmt.where(Order.mode == mode)
        with self.db.conn() as c:
            return self.db.records(c, stmt)

    def delete_mode(self, mode: str) -> int:
        from sqlalchemy import delete

        with self.db.conn() as c:
            return c.execute(delete(Order).where(Order.mode == mode)).rowcount


class ToolPositionRepository(_Table):
    MODEL = ToolPosition
    COLUMNS = ["symbol", "qty", "plan_price", "fill_price", "stop_loss", "target", "gtt_id", "entry_order_id",
               "exit_order_id", "buy_order_row", "sell_order_row", "status", "exit_price", "exit_reason", "pnl",
               "note", "outside_qty", "created_at", "opened_at", "closed_at", "updated_at", "strategy", "mode",
               "trail_gap", "peak"]

    def all(self, mode: str | None = None) -> list[dict]:
        """Newest first. mode = live | paper (None = both; rows from before paper trading count as live)."""
        stmt = select(ToolPosition).order_by(ToolPosition.id.desc())
        if mode:
            stmt = stmt.where(func.coalesce(ToolPosition.mode, "live") == mode)
        with self.db.conn() as c:
            return self.db.records(c, stmt)


def _delete_tool_mode(self, mode: str) -> int:
    from sqlalchemy import delete

    with self.db.conn() as c:
        return c.execute(delete(ToolPosition).where(ToolPosition.mode == mode)).rowcount


ToolPositionRepository.delete_mode = _delete_tool_mode


class OptionPositionRepository(_Table):
    """Options bought from the 9/21 EMA signal (kept apart from the 52-week tool portfolio)."""

    MODEL = OptionPosition
    COLUMNS = ["strategy", "underlying", "instrument_key", "trading_symbol", "option_type", "strike", "expiry", "lot_size",
               "lots", "qty", "product", "signal", "signal_time", "limit_price", "entry_price", "exit_price",
               "entry_order_id", "exit_order_id", "entry_order_row", "exit_order_row", "status", "pnl", "charges", "note",
               "created_at", "opened_at", "closed_at", "updated_at", "mode", "segment", "plan_id", "exit_wanted", "peak"]

    def get(self, position_id: int) -> dict | None:
        with self.db.conn() as c:
            rows = self.db.records(c, select(OptionPosition).where(OptionPosition.id == position_id))
        return rows[0] if rows else None

    def all(self, mode: str | None = None, plan_id: int | None = None) -> list[dict]:
        stmt = select(OptionPosition).order_by(OptionPosition.id.desc())
        if mode:
            stmt = stmt.where(func.coalesce(OptionPosition.mode, "live") == mode)
        if plan_id is not None:
            stmt = stmt.where(OptionPosition.plan_id == plan_id)
        with self.db.conn() as c:
            return [{**r, "segment": r.get("segment") or "option"} for r in self.db.records(c, stmt)]

    def delete_mode(self, mode: str) -> int:
        from sqlalchemy import delete

        with self.db.conn() as c:
            return c.execute(delete(OptionPosition).where(OptionPosition.mode == mode)).rowcount


class DayPlanRepository(_Table):
    """Intraday autopilot plans (one per day) and their activity log."""

    MODEL = DayPlan
    COLUMNS = ["date", "system", "mode", "status", "config", "state", "created_at", "ended_at", "end_reason"]

    def get(self, plan_id: int) -> dict | None:
        with self.db.conn() as c:
            rows = self.db.records(c, select(DayPlan).where(DayPlan.id == plan_id))
        return rows[0] if rows else None

    def for_date(self, day: str) -> list[dict]:
        with self.db.conn() as c:
            return self.db.records(c, select(DayPlan).where(DayPlan.date == day).order_by(DayPlan.id.desc()))

    def recent(self, limit: int = 30) -> list[dict]:
        with self.db.conn() as c:
            return self.db.records(c, select(DayPlan).order_by(DayPlan.id.desc()).limit(limit))

    def log(self, plan_id: int, time: str, message: str, level: str = "info", symbol: str | None = None) -> None:
        with self.db.conn() as c:
            c.execute(insert(PlanEvent).values(plan_id=plan_id, time=time, level=level, symbol=symbol, message=message[:1000]))

    def events(self, plan_id: int, limit: int = 300) -> list[dict]:
        with self.db.conn() as c:
            return self.db.records(c, select(PlanEvent).where(PlanEvent.plan_id == plan_id)
                                   .order_by(PlanEvent.id.desc()).limit(limit))

    def delete_mode(self, mode: str) -> int:
        from sqlalchemy import delete

        with self.db.conn() as c:
            ids = [r[0] for r in c.execute(select(DayPlan.id).where(DayPlan.mode == mode))]
            if ids:
                c.execute(delete(PlanEvent).where(PlanEvent.plan_id.in_(ids)))
            return c.execute(delete(DayPlan).where(DayPlan.mode == mode)).rowcount
