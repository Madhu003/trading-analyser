"""Read-only Upstox account views, the tool portfolio, sync and reconciliation."""
from __future__ import annotations

from typing import Any, Callable

from screener.broker import Broker, Reconciler
from screener.settings import Settings

from ..errors import AppError, Unauthorized, UpstreamError


class BrokerService:
    def __init__(self, settings: Settings):
        self.s = settings

    def _broker(self) -> Broker:
        try:
            return Broker(self.s)
        except RuntimeError as exc:  # not logged in
            raise Unauthorized(str(exc))

    @staticmethod
    def _call(fn: Callable[[], Any]) -> Any:
        """Run an Upstox call and turn its errors into app errors."""
        try:
            return fn()
        except AppError:
            raise
        except Exception as exc:
            if getattr(exc, "status", None) == 401:
                raise Unauthorized("Upstox token expired — log in again (tokens expire ~3:30 AM IST)")
            raise UpstreamError(f"Upstox error: {exc.__class__.__name__}: {str(getattr(exc, 'body', None) or exc)[:300]}")

    def overview(self) -> dict:
        return self._call(lambda: self._broker().overview())

    def order_book(self) -> list[dict]:
        return self._call(lambda: self._broker().order_book())

    def gtt_orders(self) -> list[dict]:
        return self._call(lambda: self._broker().gtt_orders())

    def holdings(self) -> list[dict]:
        return self._call(lambda: self._broker().holdings())

    def positions(self) -> list[dict]:
        return self._call(lambda: self._broker().positions())

    def trades(self) -> list[dict]:
        return self._call(lambda: self._broker().trades())

    def sync(self) -> dict:
        return self._call(lambda: self._broker().sync_orders())

    def tally(self) -> dict:
        return self._call(lambda: Reconciler(self._broker()).tally())

    def tool_positions(self) -> dict:
        return self._call(lambda: self._broker().tool_positions())
