"""Real Upstox orders: preview (no side effects) -> confirm in the UI -> place with the one-time token."""
from __future__ import annotations

from screener.constants import ORDER_MODE_LIVE
from screener.orders import OrderError, OrderService
from screener.settings import Settings

from ..errors import BadRequest


class OrdersAppService:
    def __init__(self, settings: Settings):
        self.s = settings
        self.orders = OrderService(settings)

    def log(self) -> dict:
        s = self.s
        return {"mode": ORDER_MODE_LIVE, "limits": {
            "max_order_value": s.max_order_value, "max_orders_per_day": s.max_orders_per_day,
            "price_tolerance_pct": s.price_tolerance_pct, "duplicate_window_min": s.duplicate_window_min,
            "max_open_positions": s.max_open_positions}, "orders": self.orders.orders()}

    def preview(self, action: str, symbol: str, qty, price, stop_loss, target, trail_pct=None) -> dict:
        try:
            return self.orders.preview(action, symbol, qty, price, stop_loss, target, manual=True, trail_pct=trail_pct)
        except (OrderError, RuntimeError) as exc:
            raise BadRequest(str(exc))

    def place(self, confirm_token: str) -> dict:
        try:
            return self.orders.place(confirm_token)
        except OrderError as exc:
            raise BadRequest(str(exc))
