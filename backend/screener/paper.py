"""
Paper trading — the whole order flow with virtual money, for testing the app safely.

  • One switch for the whole app: TradingMode (kv "trading_mode"), LIVE by default.
  • In PAPER mode the order services swap their Upstox executor for PaperExecutor: nothing is ever
    sent to Upstox's order API. Market data (live prices) still comes from Upstox, read-only.
  • Paper rows are tagged mode="paper" in orders / tool_positions / option_positions and are kept
    out of every live view, live sync and live reconciliation (and vice versa).
  • Paper fills happen at once at the live price (LTP); 52-week stop-loss / target are checked
    against the live price whenever the paper positions are looked at.
  • PaperAccount: virtual cash = starting cash + realised P&L − money in open paper positions.
"""
from __future__ import annotations

import json
import logging
import secrets
from datetime import datetime

from .constants import IST, LOGGER_NAME, ORDER_MODE_LIVE, ORDER_MODE_PAPER, ExitReason, ToolStatus
from .repositories import Repositories

log = logging.getLogger(LOGGER_NAME)

MODE_KEY = "trading_mode"
ACCOUNT_KEY = "paper_account"
DEFAULT_PAPER_CASH = 500_000.0
MODES = (ORDER_MODE_LIVE, ORDER_MODE_PAPER)


def _now() -> str:
    return datetime.now(IST).isoformat(timespec="seconds")


class TradingMode:
    """live (real Upstox orders) or paper (virtual money). Stored in the database, LIVE unless set."""

    @staticmethod
    def get(repos: Repositories) -> str:
        value, _ = repos.kv.get(MODE_KEY)
        return value if value in MODES else ORDER_MODE_LIVE

    @staticmethod
    def set(repos: Repositories, mode: str) -> str:
        if mode not in MODES:
            raise ValueError(f"mode must be one of {', '.join(MODES)}")
        repos.kv.set(MODE_KEY, mode)
        log.warning("[MODE] trading mode set to %s", mode.upper())
        return mode

    @staticmethod
    def is_paper(repos: Repositories) -> bool:
        return TradingMode.get(repos) == ORDER_MODE_PAPER


class PaperAccount:
    """Virtual cash for paper trading."""

    def __init__(self, repos: Repositories):
        self.repos = repos

    def _meta(self) -> dict:
        value, _ = self.repos.kv.get(ACCOUNT_KEY)
        try:
            meta = json.loads(value) if value else {}
        except ValueError:
            meta = {}
        return {"starting_cash": float(meta.get("starting_cash") or DEFAULT_PAPER_CASH), "since": meta.get("since")}

    def summary(self) -> dict:
        meta = self._meta()
        tools = self.repos.tool_positions.all(ORDER_MODE_PAPER)
        options = self.repos.options.all(ORDER_MODE_PAPER)
        invested = sum((p.get("fill_price") or p.get("plan_price") or 0) * p["qty"]
                       for p in tools if p["status"] in (ToolStatus.OPEN, ToolStatus.EXITING))
        invested += sum((p.get("entry_price") or 0) * p["qty"] for p in options if p["status"] in ("OPEN", "EXITING"))
        realised = sum(p.get("pnl") or 0 for p in tools if p["status"] == ToolStatus.CLOSED)
        realised += sum((p.get("pnl") or 0) - (p.get("charges") or 0) for p in options if p["status"] == "CLOSED")
        cash = meta["starting_cash"] + realised - invested
        closed = [p for p in tools if p["status"] == ToolStatus.CLOSED] + [p for p in options if p["status"] == "CLOSED"]
        return {"starting_cash": round(meta["starting_cash"], 2), "cash": round(cash, 2), "invested": round(invested, 2),
                "realised_pnl": round(realised, 2), "closed_trades": len(closed),
                "open_positions": sum(p["status"] in (ToolStatus.OPEN, ToolStatus.EXITING) for p in tools)
                + sum(p["status"] in ("OPEN", "EXITING") for p in options),
                "since": meta["since"]}

    def cash(self) -> float:
        return self.summary()["cash"]

    def reset(self, starting_cash: float | None = None) -> dict:
        """Delete every paper order and position and start again with fresh virtual cash."""
        cash = float(starting_cash or DEFAULT_PAPER_CASH)
        if cash <= 0:
            raise ValueError("starting cash must be positive")
        n = self.repos.orders.delete_mode(ORDER_MODE_PAPER)
        n += self.repos.tool_positions.delete_mode(ORDER_MODE_PAPER)
        n += self.repos.options.delete_mode(ORDER_MODE_PAPER)
        n += self.repos.plans.delete_mode(ORDER_MODE_PAPER)
        self.repos.kv.set(ACCOUNT_KEY, json.dumps({"starting_cash": cash, "since": _now()}))
        log.info("[PAPER] account reset to ₹%s (%d rows removed)", cash, n)
        return self.summary()


class PaperExecutor:
    """Stands in for Upstox when placing orders in paper mode: fills at once, never calls Upstox."""

    @staticmethod
    def order_id() -> str:
        return f"PAPER-{secrets.token_hex(5).upper()}"

    def fill(self, side: str, qty: int, price: float) -> dict:
        return {"order_id": self.order_id(), "status": "PAPER_FILLED", "avg_price": float(price),
                "message": f"paper {side.lower()} {qty} filled at ₹{float(price):,.2f} (virtual money)"}


class PaperBook:
    """52-week paper positions: live P&L and stop-loss / target exits checked against the live price."""

    def __init__(self, repos: Repositories):
        self.repos = repos

    def check_exits(self, last: dict[str, float]) -> list[dict]:
        """last = {symbol: live price}. Closes OPEN paper positions whose stop or target was touched."""
        changes = []
        for p in self.repos.tool_positions.all(ORDER_MODE_PAPER):
            ltp = last.get(p["symbol"])
            if p["status"] != ToolStatus.OPEN or not ltp:
                continue
            entry = float(p.get("fill_price") or p.get("plan_price") or 0)
            stop, reason_sl = float(p.get("stop_loss") or 0), ExitReason.SL_HIT
            if p.get("trail_gap"):                      # trailing stop-loss: follows the highest price, never moves down
                peak = max(float(p.get("peak") or entry), ltp)
                if peak != p.get("peak"):
                    self.repos.tool_positions.update(p["id"], peak=peak)
                trailed = round(peak - float(p["trail_gap"]), 2)
                if trailed > stop:
                    stop, reason_sl = trailed, ExitReason.TSL_HIT
            hit = None
            if stop and ltp <= stop:
                hit = (reason_sl, stop if ltp >= stop * 0.98 else ltp)
            elif p.get("target") and ltp >= float(p["target"]):
                hit = (ExitReason.TGT_HIT, float(p["target"]))
            if hit:
                reason, price = hit
                pnl = round((price - entry) * int(p["qty"]), 2)
                self.repos.tool_positions.update(p["id"], status=ToolStatus.CLOSED, exit_price=price, exit_reason=reason,
                                                 pnl=pnl, closed_at=_now(), updated_at=_now(), note=f"paper: {reason}")
                changes.append({"id": p["id"], "symbol": p["symbol"], "reason": reason, "pnl": pnl})
        return changes
