"""
The tool's own portfolio — every position opened from this app, tracked separately from shares
you bought directly in Upstox (the same stock can be held both ways).

Lifecycle of a tool position:

    PENDING  ──entry filled──▶  OPEN  ──stop / target leg fires──▶  CLOSED (SL Hit / TGT Hit)
       │                          │
       │                          ├──"Sell & clear GTT" from the tool──▶  EXITING ──filled──▶ CLOSED (Sold from tool)
       │                          │                                         └─rejected──▶ OPEN (GTT already cancelled!)
       │                          └──GTT gone and demat < your shares + tool's──▶  CLOSED (Closed outside tool)
       └──GTT cancelled / expired / entry rejected──▶  CANCELLED

reconcile() is pure logic over plain data (GTTs, order lookups, held quantities), so it is unit
tested without Upstox; Broker.sync_orders() feeds it the live data.
"""
from __future__ import annotations

from datetime import datetime
from typing import Callable

from .constants import IST, TOOL_ACTIVE, TOOL_HOLDING, ExitReason, GttLeg, ToolStatus, Upstox
from .repositories import Repositories, ToolPositionRepository

ACTIVE = TOOL_ACTIVE
HOLDING = TOOL_HOLDING          # the tool owns the shares
FIRED = Upstox.LEG_FIRED
DEAD = Upstox.LEG_DEAD
COMPLETE = Upstox.ORDER_COMPLETE.upper()
REJECTED_OR_CANCELLED = (Upstox.ORDER_REJECTED.upper(), Upstox.ORDER_CANCELLED.upper())


def _now() -> str:
    return datetime.now(IST).isoformat(timespec="seconds")


def _up(v) -> str:
    return str(v or "").upper()


class ToolPortfolio:
    """Positions of one mode: "live" (real, reconciled with Upstox) or "paper" (virtual money)."""

    def __init__(self, repo: ToolPositionRepository, mode: str = "live"):
        self.repo = repo
        self.mode = mode

    @classmethod
    def for_repos(cls, repos: Repositories, mode: str = "live") -> "ToolPortfolio":
        return cls(repos.tool_positions, mode)

    # ------------------------------------------------------------ queries
    def all(self) -> list[dict]:
        return self.repo.all(self.mode)

    def active(self) -> list[dict]:
        return [p for p in self.all() if p["status"] in ACTIVE]

    def active_for(self, symbol: str) -> dict | None:
        return next((p for p in self.active() if p["symbol"] == symbol.upper()), None)

    def owned_qty(self) -> dict[str, int]:
        """Shares the tool owns per symbol (OPEN / EXITING positions)."""
        out: dict[str, int] = {}
        for p in self.all():
            if p["status"] in HOLDING:
                out[p["symbol"]] = out.get(p["symbol"], 0) + int(p["qty"])
        return out

    # ------------------------------------------------------------ events from the order flow
    def opened(self, *, symbol: str, qty: int, price: float, stop_loss: float, target: float,
               gtt_id: str, buy_order_row: int | None = None, trail_gap: float | None = None) -> int:
        return self.repo.add({
            "symbol": symbol, "qty": qty, "plan_price": price, "stop_loss": stop_loss, "target": target,
            "trail_gap": trail_gap or None, "peak": price,
            "gtt_id": gtt_id, "buy_order_row": buy_order_row, "status": ToolStatus.PENDING, "created_at": _now(),
            "updated_at": _now(), "note": "GTT placed — waiting for the buy to fill", "mode": self.mode,
        })

    def selling(self, position_id: int, *, order_id: str, sell_order_row: int | None = None) -> None:
        self.repo.update(position_id, status=ToolStatus.EXITING, exit_order_id=order_id,
                                     sell_order_row=sell_order_row, updated_at=_now(),
                                     note="Sell sent from the tool — waiting for the fill")

    # ------------------------------------------------------------ reconciliation
    def reconcile(self, gtts: list[dict], held_qty: dict[str, int],
                  order_lookup: Callable[[str], dict | None]) -> list[dict]:
        """
        Move positions along their lifecycle using what the broker reports.
          gtts         : Broker.gtt_orders() rows ({gtt_order_id, legs:[{strategy, status, order_id, trigger_price}]})
          held_qty     : {symbol: shares currently in the demat (holdings + T1 + today's delivery)}
          order_lookup : order_id -> {status, avg_price} or None
        Returns the list of changes made.
        """
        by_id = {g["gtt_order_id"]: g for g in gtts}
        changes = []
        for p in self.active():
            update = self._next_state(p, by_id, held_qty, order_lookup)
            if update:
                update["updated_at"] = _now()
                self.repo.update(p["id"], **update)
                changes.append({"id": p["id"], "symbol": p["symbol"], "from": p["status"], **update})
        return changes

    @staticmethod
    def _fired(leg: dict | None) -> bool:
        return bool(leg) and (bool(leg.get("order_id")) or _up(leg.get("status")) in FIRED)

    def _next_state(self, p: dict, gtts: dict, held_qty: dict[str, int], lookup) -> dict | None:
        gtt = next((gtts[x] for x in str(p.get("gtt_id") or "").split(",") if x in gtts), None)
        legs = {leg["strategy"]: leg for leg in (gtt or {}).get("legs", [])}
        dead = gtt is None or (legs and all(_up(leg.get("status")) in DEAD for leg in legs.values()))
        held = held_qty.get(p["symbol"], 0)

        if p["status"] == ToolStatus.PENDING:
            entry = legs.get(GttLeg.ENTRY)
            if self._fired(entry):
                order = lookup(entry["order_id"]) if entry.get("order_id") else None
                st = _up((order or {}).get("status"))
                if st in REJECTED_OR_CANCELLED:
                    return {"status": ToolStatus.CANCELLED, "note": f"Entry order {st.lower()}: {(order or {}).get('message') or ''}".strip()}
                if st == COMPLETE or held >= int(p["qty"]):
                    fill = (order or {}).get("avg_price") or p["plan_price"]
                    # shares you already held outside the tool when this position opened
                    outside = max(held - int(p["qty"]), 0)
                    return {"status": ToolStatus.OPEN, "fill_price": fill, "entry_order_id": entry.get("order_id"),
                            "outside_qty": outside, "opened_at": _now(),
                            "note": "Bought — stop-loss and target GTT active"
                                    + (f" ({outside} more held outside the tool)" if outside else "")}
                return None
            if dead:
                return {"status": ToolStatus.CANCELLED, "note": "GTT cancelled / expired before the buy filled"}
            return None

        if p["status"] == ToolStatus.OPEN:
            for strategy, reason in ((GttLeg.STOPLOSS, ExitReason.SL_HIT), (GttLeg.TARGET, ExitReason.TGT_HIT)):
                leg = legs.get(strategy)
                if self._fired(leg):
                    order = lookup(leg["order_id"]) if leg.get("order_id") else None
                    if _up((order or {}).get("status")) in ("", COMPLETE):
                        price = (order or {}).get("avg_price") or leg.get("trigger_price")
                        return self._closed(p, price, reason, leg.get("order_id"))
            if dead and held < int(p["qty"]) + int(p.get("outside_qty") or 0):
                return self._closed(p, None, ExitReason.CLOSED_OUTSIDE, None,
                                    note="GTT gone and the demat dropped below your shares + the tool's — "
                                         "the tool's shares were sold outside the tool")
            return None

        if p["status"] == ToolStatus.EXITING:
            order = lookup(p["exit_order_id"]) if p.get("exit_order_id") else None
            st = _up((order or {}).get("status"))
            if st == COMPLETE:
                return self._closed(p, order.get("avg_price"), ExitReason.SOLD_FROM_TOOL, p.get("exit_order_id"))
            if st in REJECTED_OR_CANCELLED:
                return {"status": ToolStatus.OPEN, "note": f"Sell {st.lower()} — the GTT was already cancelled, so this "
                                                  f"position has NO stop-loss now. Place a new GTT in Upstox."}
        return None

    @staticmethod
    def _closed(p: dict, price, reason: str, order_id, note: str | None = None) -> dict:
        fill = p.get("fill_price") or p.get("plan_price")
        pnl = round((float(price) - float(fill)) * int(p["qty"]), 2) if price and fill else None
        return {"status": ToolStatus.CLOSED, "exit_price": price, "exit_reason": reason, "exit_order_id": order_id or p.get("exit_order_id"),
                "closed_at": _now(), "pnl": pnl, "note": note or reason}
