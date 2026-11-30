"""Trading tables: the order log and the tool's own positions."""
from __future__ import annotations

from ..db import clean_value
from .base import Repository


class OrderRepository(Repository):
    COLUMNS = ["time", "mode", "action", "symbol", "qty", "price", "stop_loss", "target", "value",
               "status", "order_id", "gtt_id", "message"]
    UPDATABLE = {"status", "order_id", "gtt_id", "message", "broker_status", "synced_at"}

    def add(self, row: dict) -> int:
        """Returns the new order row id."""
        with self.db.conn() as c:
            return c.execute(f"INSERT INTO orders ({', '.join(self.COLUMNS)}) "
                             f"VALUES ({', '.join(['%s'] * len(self.COLUMNS))}) RETURNING id",
                             [clean_value(row.get(k)) for k in self.COLUMNS]).fetchone()["id"]

    def update(self, row_id: int, **fields) -> None:
        fields = {k: v for k, v in fields.items() if k in self.UPDATABLE}
        if fields:
            with self.db.conn() as c:
                c.execute(f"UPDATE orders SET {', '.join(f'{k} = %s' for k in fields)} WHERE id = %s",
                          [*map(clean_value, fields.values()), row_id])

    def all(self, limit: int = 1000) -> list[dict]:
        """Newest first."""
        with self.db.conn() as c:
            return self.db.records(c, "SELECT * FROM orders ORDER BY time DESC, id DESC LIMIT %s", (limit,))


class ToolPositionRepository(Repository):
    COLUMNS = ["symbol", "qty", "plan_price", "fill_price", "stop_loss", "target", "gtt_id", "entry_order_id",
               "exit_order_id", "buy_order_row", "sell_order_row", "status", "exit_price", "exit_reason", "pnl",
               "note", "outside_qty", "created_at", "opened_at", "closed_at", "updated_at"]

    def add(self, row: dict) -> int:
        cols = [k for k in self.COLUMNS if k in row]
        with self.db.conn() as c:
            return c.execute(f"INSERT INTO tool_positions ({', '.join(cols)}) "
                             f"VALUES ({', '.join(['%s'] * len(cols))}) RETURNING id",
                             [clean_value(row[k]) for k in cols]).fetchone()["id"]

    def update(self, position_id: int, **fields) -> None:
        fields = {k: v for k, v in fields.items() if k in self.COLUMNS}
        if fields:
            with self.db.conn() as c:
                c.execute(f"UPDATE tool_positions SET {', '.join(f'{k} = %s' for k in fields)} WHERE id = %s",
                          [*map(clean_value, fields.values()), position_id])

    def all(self) -> list[dict]:
        """Newest first."""
        with self.db.conn() as c:
            return self.db.records(c, "SELECT * FROM tool_positions ORDER BY id DESC")
