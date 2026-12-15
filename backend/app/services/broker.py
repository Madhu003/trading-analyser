"""Read-only Upstox account views, the tool portfolio, sync and reconciliation."""
from __future__ import annotations

import json
from typing import Any, Callable

from screener.broker import Broker, Reconciler
from screener.constants import ORDER_MODE_PAPER, ToolStatus
from screener.paper import PaperBook, TradingMode
from screener.repositories import Repositories
from screener.settings import Settings
from screener.universe import Universe
from screener.weekly_pilot import PLAN_KEY
from screener.upstox import UpstoxClient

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

    def mf_holdings(self) -> list[dict]:
        return self._call(lambda: self._broker().mf_holdings())

    def positions(self) -> list[dict]:
        return self._call(lambda: self._broker().positions())

    def trades(self) -> list[dict]:
        return self._call(lambda: self._broker().trades())

    def sync(self) -> dict:
        return self._call(lambda: self._broker().sync_orders())

    def tally(self) -> dict:
        return self._call(lambda: Reconciler(self._broker()).tally())

    def tool_positions(self) -> dict:
        repos = Repositories.for_schema(self.s.db_schema)
        data = self._paper_positions(repos) if TradingMode.is_paper(repos) else {**self._call(lambda: self._broker().tool_positions()), "mode": "live"}
        raw, _ = repos.kv.get(PLAN_KEY)       # positions the weekly Autopilot bought are "auto"; the rest were bought by hand
        try:
            auto = set((json.loads(raw) if raw else {}).get("position_ids") or [])
        except ValueError:
            auto = set()
        for p in data.get("positions") or []:
            p["auto"] = p.get("id") in auto
        return data

    def _paper_positions(self, repos: Repositories) -> dict:
        """Paper 52-week positions: live prices from Upstox when connected, stop / target checked against them."""
        uni = {x.symbol: x for x in Universe(self.s, repos).stocks()}
        open_syms = {p["symbol"] for p in repos.tool_positions.all(ORDER_MODE_PAPER) if p["status"] == ToolStatus.OPEN}
        last: dict[str, float] = {}
        if open_syms and self.s.has_upstox_token:
            try:
                keys = {uni[sym].upstox_key: sym for sym in open_syms if sym in uni}
                last = {keys[k]: v for k, v in UpstoxClient(self.s).ltp(list(keys)).items() if k in keys}
            except Exception:
                last = {}
        changes = PaperBook(repos).check_exits(last)
        rows = repos.tool_positions.all(ORDER_MODE_PAPER)
        for p in rows:
            p["name"] = uni[p["symbol"]].name if p["symbol"] in uni else ""
            entry = p.get("fill_price") or p.get("plan_price")
            p["invested"] = round(entry * p["qty"], 2) if entry else None
            if p["status"] == ToolStatus.OPEN:
                p["ltp"] = last.get(p["symbol"])
                p["unrealized_pnl"] = round((p["ltp"] - entry) * p["qty"], 2) if p["ltp"] and entry else None
        return {"positions": rows, "changes": changes, "mode": ORDER_MODE_PAPER}
