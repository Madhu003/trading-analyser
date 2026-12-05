"""Order tracker: where every order placed from the app is now (sent -> waiting -> bought -> closed / failed)."""
from __future__ import annotations

from screener.constants import OrderLogStatus, Side, ToolStatus
from screener.repositories import Repositories

BUY_STEPS = ["Sent to Upstox", "Waiting for entry price", "Bought", "Closed"]
OPTION_STEPS = ["Sent to Upstox", "Bought", "Sold"]
OPTION_STAGE = {"PENDING": ("waiting", 1, "Limit buy sent — waiting to fill"), "OPEN": ("holding", 2, "Holding — exit from the EMA page"),
                "EXITING": ("exiting", 2, "Limit sell sent — waiting to fill"), "CLOSED": ("closed", 3, None),
                "CANCELLED": ("cancelled", 1, "The buy was cancelled"), "FAILED": ("failed", 1, None)}
SELL_STEPS = ["Sent to Upstox", "Sold"]


def _broker(o: dict) -> str:
    return (o.get("broker_status") or "").lower()


class TrackerService:
    def __init__(self, repos: Repositories):
        self.repos = repos

    def stage(self, o: dict, pos: dict | None) -> tuple[str, int, str]:
        """(stage id, steps completed, one-line explanation)."""
        b = _broker(o)
        if o.get("mode") == "paper" and o.get("status") != OrderLogStatus.PAPER_FILLED:
            return "test", 0, "Old test order (never sent to Upstox)"
        if o.get("status") == OrderLogStatus.FAILED or "rejected" in b:
            return "failed", 1, o.get("message") or "Upstox rejected the order"
        if o.get("action") == Side.BUY:
            if pos:
                st = pos["status"]
                if st == ToolStatus.PENDING:
                    return "waiting", 1, "GTT is live — buys when the price reaches the entry"
                if st == ToolStatus.OPEN:
                    return "holding", 3, "Bought — stop-loss and target are active"
                if st == ToolStatus.EXITING:
                    return "exiting", 3, "Sell sent — waiting for it to fill"
                if st == ToolStatus.CLOSED:
                    return "closed", 4, pos.get("exit_reason") or "Closed"
                if st == ToolStatus.CANCELLED:
                    return "cancelled", 1, pos.get("note") or "The buy never filled"
            if "cancelled" in b:
                return "cancelled", 1, o.get("broker_status")
            if "triggered" in b or "complete" in b:
                return "holding", 3, o.get("broker_status")
            return "waiting", 1, o.get("broker_status") or "Sent — sync with Upstox to see the latest status"
        if "complete" in b:
            return "filled", 2, o.get("broker_status")
        if "cancelled" in b:
            return "cancelled", 1, o.get("broker_status")
        return "sent", 1, o.get("broker_status") or "Sent — sync with Upstox to see the latest status"

    def orders(self) -> dict:
        positions = self.repos.tool_positions.all()
        by_buy = {p["buy_order_row"]: p for p in positions if p.get("buy_order_row")}
        by_sell = {p["sell_order_row"]: p for p in positions if p.get("sell_order_row")}
        options = self.repos.options.all()
        opt_buy = {p["entry_order_row"]: p for p in options if p.get("entry_order_row")}
        opt_sell = {p["exit_order_row"]: p for p in options if p.get("exit_order_row")}
        out = []
        for o in self.repos.orders.all():
            opt = opt_buy.get(o["id"]) or opt_sell.get(o["id"])
            if opt and o.get("status") != OrderLogStatus.FAILED:
                stage, done, detail = OPTION_STAGE.get(opt["status"], ("sent", 1, None))
                if o["id"] == opt.get("exit_order_row"):      # the exit order itself: sent -> sold
                    stage, done = ("filled", 2) if opt["status"] == "CLOSED" else ("sent", 1)
                    steps = SELL_STEPS
                else:
                    steps = OPTION_STEPS
                detail = detail or opt.get("note") or opt["status"].lower()
                pos = {"id": opt["id"], "status": opt["status"], "pnl": opt.get("pnl"), "fill_price": opt.get("entry_price"),
                       "exit_price": opt.get("exit_price")}
                out.append(self._row(o, stage, steps, done, detail, pos))
                continue
            pos = by_buy.get(o["id"]) or by_sell.get(o["id"])
            stage, done, detail = self.stage(o, pos if o.get("action") == Side.BUY else None)
            steps = BUY_STEPS if o.get("action") == Side.BUY else SELL_STEPS
            out.append(self._row(o, stage, steps, done, detail, None if not pos else {
                "id": pos["id"], "status": pos["status"], "pnl": pos.get("pnl"), "fill_price": pos.get("fill_price"),
                "exit_price": pos.get("exit_price")}))
        active = {"waiting", "holding", "exiting", "sent"}
        counts = {"active": sum(o["stage"] in active for o in out), "closed": sum(o["stage"] in ("closed", "filled") for o in out),
                  "failed": sum(o["stage"] in ("failed", "cancelled") for o in out), "all": len(out)}
        return {"orders": out, "counts": counts}

    @staticmethod
    def _row(o, stage, steps, done, detail, position) -> dict:
        if o.get("mode") == "paper" and o.get("status") == OrderLogStatus.PAPER_FILLED:
            # paper orders never reach Upstox and fill at once: no "sent" / "waiting" steps
            if "Waiting for entry price" in steps:
                steps = [x for x in steps if x != "Waiting for entry price"]
                done = done - 1 if done >= 2 else done
            steps = ["Paper order (virtual money)" if x == "Sent to Upstox" else x for x in steps]
        return {
                "id": o["id"], "time": o["time"], "mode": o.get("mode") or "live", "strategy": o.get("strategy") or "52w", "action": o.get("action"),
                "symbol": o.get("symbol"), "qty": o.get("qty"), "price": o.get("price"), "stop_loss": o.get("stop_loss"),
                "target": o.get("target"), "value": o.get("value"), "order_id": o.get("order_id"), "gtt_id": o.get("gtt_id"),
                "status": o.get("status"), "broker_status": o.get("broker_status"), "synced_at": o.get("synced_at"),
                "message": o.get("message"), "stage": stage, "steps": steps, "done": done, "detail": detail,
                "position": position,
        }
