"""Bookkeeping: closed trades from the app + entries added by hand, with P&L summaries."""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any

from screener.constants import ToolStatus
from screener.repositories import Repositories

from ..errors import NotFound, Unprocessable

KINDS = {
    "trade": "Trade",            # amount = (exit - entry) x qty (x -1 for SHORT) - charges
    "charge": "Charge / fee",    # amount < 0 (AMC, DP charges, data fees ...)
    "income": "Income",          # amount > 0 (dividend, interest ...)
    "deposit": "Money added",    # capital in (not P&L)
    "withdrawal": "Money taken out",
}
PNL_KINDS = ("trade", "charge", "income")


def _num(v, name, required=False):
    if v in (None, ""):
        if required:
            raise Unprocessable(f"{name} is required")
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        raise Unprocessable(f"{name} must be a number")


class BooksService:
    def __init__(self, repos: Repositories):
        self.repos = repos

    # ---------------------------------------------------------------- entries
    def add(self, raw: dict[str, Any]) -> dict:
        kind = str(raw.get("kind") or "trade")
        if kind not in KINDS:
            raise Unprocessable(f"kind must be one of {', '.join(KINDS)}")
        try:
            day = date.fromisoformat(str(raw.get("date") or date.today().isoformat())).isoformat()
        except ValueError:
            raise Unprocessable("date must look like 2026-12-05")
        row = {"date": day, "kind": kind, "strategy": (raw.get("strategy") or None), "note": (raw.get("note") or "")[:500]}
        if kind == "trade":
            side = str(raw.get("side") or "LONG").upper()
            if side not in ("LONG", "SHORT"):
                raise Unprocessable("side must be LONG or SHORT")
            qty = _num(raw.get("qty"), "Quantity", True)
            entry = _num(raw.get("entry_price"), "Buy / entry price", True)
            exit_ = _num(raw.get("exit_price"), "Sell / exit price", True)
            charges = _num(raw.get("charges"), "Charges") or 0.0
            if qty <= 0 or entry <= 0 or exit_ <= 0 or charges < 0:
                raise Unprocessable("quantity and prices must be positive, charges can't be negative")
            symbol = str(raw.get("symbol") or "").strip().upper()
            if not symbol:
                raise Unprocessable("Symbol is required")
            amount = (exit_ - entry) * qty * (1 if side == "LONG" else -1) - charges
            row.update(symbol=symbol, side=side, qty=qty, entry_price=entry, exit_price=exit_, charges=charges,
                       amount=round(amount, 2))
        else:
            value = abs(_num(raw.get("amount"), "Amount", True))
            row.update(amount=round(-value if kind in ("charge", "withdrawal") else value, 2),
                       symbol=(str(raw.get("symbol") or "").strip().upper() or None))
        self.repos.journal.add(row)
        return self.books()

    def delete(self, entry_id: int) -> dict:
        if not self.repos.journal.delete(entry_id):
            raise NotFound("Entry not found (entries from app orders can't be deleted here)")
        return self.books()

    # ---------------------------------------------------------------- views
    def entries(self, mode: str = "live") -> list[dict]:
        """Live books: closed real trades + manual entries. Paper books: closed paper trades only."""
        manual = [] if mode == "paper" else [{**r, "id": f"j-{r['id']}", "entry_id": r["id"], "source": "manual"}
                                             for r in self.repos.journal.all()]
        app = []
        for p in self.repos.tool_positions.all(mode):
            if p["status"] != ToolStatus.CLOSED or p.get("pnl") is None:
                continue
            app.append({
                "id": f"p-{p['id']}", "entry_id": None, "source": "app", "kind": "trade",
                "date": str(p.get("closed_at") or p.get("updated_at") or "")[:10], "strategy": p.get("strategy") or "52w",
                "symbol": p["symbol"], "side": "LONG", "qty": p["qty"], "entry_price": p.get("fill_price") or p.get("plan_price"),
                "exit_price": p.get("exit_price"), "charges": None, "amount": round(float(p["pnl"]), 2),
                "note": p.get("exit_reason") or "", "created_at": p.get("closed_at"),
            })
        for p in self.repos.options.all(mode):
            if p["status"] != "CLOSED" or p.get("pnl") is None:
                continue
            charges = float(p.get("charges") or 0)
            app.append({
                "id": f"o-{p['id']}", "entry_id": None, "source": "app", "kind": "trade",
                "date": str(p.get("closed_at") or p.get("updated_at") or "")[:10], "strategy": p.get("strategy") or "ema",
                "symbol": p["trading_symbol"], "side": "LONG", "qty": p["qty"], "entry_price": p.get("entry_price"),
                "exit_price": p.get("exit_price"), "charges": charges, "amount": round(float(p["pnl"]) - charges, 2),
                "note": f"{p.get('note') or ''} (charges estimated)".strip(), "created_at": p.get("closed_at"),
            })
        return sorted(manual + app, key=lambda r: (r["date"] or "", str(r["id"])), reverse=True)

    @staticmethod
    def summarise(rows: list[dict]) -> dict:
        trades = [r for r in rows if r["kind"] == "trade"]
        pnl_rows = [r for r in rows if r["kind"] in PNL_KINDS]
        wins = [r for r in trades if (r["amount"] or 0) > 0]
        by_strategy: dict[str, dict] = defaultdict(lambda: {"pnl": 0.0, "trades": 0, "wins": 0})
        by_month: dict[str, dict] = defaultdict(lambda: {"pnl": 0.0, "trades": 0})
        for r in pnl_rows:
            key = r.get("strategy") or "other"
            by_strategy[key]["pnl"] += r["amount"] or 0
            by_month[(r["date"] or "")[:7]]["pnl"] += r["amount"] or 0
            if r["kind"] == "trade":
                by_strategy[key]["trades"] += 1
                by_strategy[key]["wins"] += 1 if (r["amount"] or 0) > 0 else 0
                by_month[(r["date"] or "")[:7]]["trades"] += 1
        deposits = sum(r["amount"] for r in rows if r["kind"] == "deposit")
        withdrawals = -sum(r["amount"] for r in rows if r["kind"] == "withdrawal")
        gross_win = sum(r["amount"] for r in wins)
        gross_loss = -sum(r["amount"] for r in trades if (r["amount"] or 0) <= 0)
        return {
            "realised_pnl": round(sum(r["amount"] or 0 for r in pnl_rows), 2),
            "trading_pnl": round(sum(r["amount"] or 0 for r in trades), 2),
            "charges": round(sum(r["charges"] or 0 for r in trades) - sum(r["amount"] for r in rows if r["kind"] == "charge"), 2),
            "income": round(sum(r["amount"] for r in rows if r["kind"] == "income"), 2),
            "trades": len(trades), "wins": len(wins),
            "win_rate_pct": round(len(wins) / len(trades) * 100, 1) if trades else None,
            "profit_factor": round(gross_win / gross_loss, 2) if gross_loss > 0 else None,
            "deposits": round(deposits, 2), "withdrawals": round(withdrawals, 2), "net_added": round(deposits - withdrawals, 2),
            "by_strategy": [{"strategy": k, **{x: round(y, 2) if isinstance(y, float) else y for x, y in v.items()}}
                            for k, v in sorted(by_strategy.items())],
            "by_month": [{"month": k, "pnl": round(v["pnl"], 2), "trades": v["trades"]} for k, v in sorted(by_month.items())],
        }

    def books(self, start: str | None = None, end: str | None = None, mode: str = "live") -> dict:
        if mode not in ("live", "paper"):
            raise Unprocessable("mode must be live or paper")
        rows = self.entries(mode)
        if start:
            rows = [r for r in rows if (r["date"] or "") >= start]
        if end:
            rows = [r for r in rows if (r["date"] or "") <= end]
        return {"entries": rows, "summary": self.summarise(rows), "kinds": KINDS, "mode": mode}
