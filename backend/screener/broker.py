"""
Read-only views of the Upstox account + reconciliation ("tally") with our order log.

Nothing here places, modifies or cancels anything — that only happens in orders.py,
behind the confirmation flow.

  overview()     profile, funds, market status
  order_book()   today's orders with a simple bucket: pending / executed / rejected / cancelled
  gtt_orders()   GTT (stop-loss / target) orders and each leg's status
  holdings()     delivery holdings (settled + T1)
  positions()    today's positions
  trades()       today's fills
  sync_orders()  write the broker's real status back into our orders table

Reconciler.tally() runs connection checks and compares our log with what Upstox actually has.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from .db import Database
from .settings import Settings
from .universe import Universe
from .upstox import UpstoxClient

log = logging.getLogger("screener")
IST = timezone(timedelta(hours=5, minutes=30))
V = "2.0"

PENDING = {"open", "trigger pending", "after market order req received", "put order req received",
           "validation pending", "open pending", "modify pending", "cancel pending", "modify validation pending",
           "modify after market order req received", "cancelled after market order", "not modified"}
BUCKET = {"complete": "executed", "rejected": "rejected", "cancelled": "cancelled"}


def _bucket(status: str | None) -> str:
    st = (status or "").lower()
    if st in BUCKET:
        return BUCKET[st]
    return "pending" if st in PENDING or st else "unknown"


def _ms_to_iso(ms) -> str | None:
    try:
        return datetime.fromtimestamp(int(ms) / 1000, IST).isoformat(timespec="seconds")
    except (TypeError, ValueError, OSError):
        return None


def _sym(x) -> str:
    return (getattr(x, "trading_symbol", None) or getattr(x, "tradingsymbol", None) or "").upper()


class Broker:
    """Read-only views of the Upstox account."""

    def __init__(self, s: Settings):
        self.s = s
        self.db = Database.open(s.db_file)
        self.client = UpstoxClient(s)
        self.sdk, self.api = self.client.connect()  # raises if not logged in

    # ------------------------------------------------------------- views
    def overview(self) -> dict:
        p = self.sdk.UserApi(self.api).get_profile(V).data
        funds = self.sdk.UserApi(self.api).get_user_fund_margin(V).data or {}
        eq = funds.get("equity") or funds.get("SEC")
        market = self.sdk.MarketHolidaysAndTimingsApi(self.api).get_market_status("NSE").data.status
        return {
            "user_name": p.user_name, "user_id": p.user_id, "broker": "Upstox",
            "available_margin": getattr(eq, "available_margin", None), "used_margin": getattr(eq, "used_margin", None),
            "market_status": market,
        }

    def order_book(self) -> list[dict]:
        rows = self.sdk.OrderApi(self.api).get_order_book(V).data or []
        out = []
        for o in rows:
            out.append({
                "order_id": o.order_id, "time": o.order_timestamp, "symbol": _sym(o), "side": o.transaction_type,
                "qty": o.quantity, "filled": o.filled_quantity, "pending": o.pending_quantity,
                "price": o.price, "trigger_price": o.trigger_price, "avg_price": o.average_price,
                "order_type": o.order_type, "product": o.product, "status": o.status,
                "bucket": _bucket(o.status), "message": o.status_message, "tag": o.tag,
                "from_tool": (o.tag or "") == "52wh",
            })
        return sorted(out, key=lambda r: str(r["time"]), reverse=True)

    def gtt_orders(self) -> list[dict]:
        rows = self.sdk.OrderApiV3(self.api).get_gtt_order_details().data or []
        out = []
        for g in rows:
            legs = [{"strategy": r.strategy, "trigger_type": r.trigger_type, "trigger_price": r.trigger_price,
                     "status": r.status, "order_id": r.order_id, "message": r.message,
                     "side": r.transaction_type} for r in (g.rules or [])]
            states = {(leg["status"] or "").upper() for leg in legs}
            if states and states <= {"CANCELLED", "EXPIRED"}:
                state = "cancelled"
            elif "TRIGGERED" in states and not (states - {"TRIGGERED", "CANCELLED", "EXPIRED"}):
                state = "done"
            elif "FAILED" in states:
                state = "failed"
            else:
                state = "active"
            out.append({"gtt_order_id": g.gtt_order_id, "symbol": (g.trading_symbol or "").upper(), "qty": g.quantity,
                        "type": g.type, "product": g.product, "created_at": _ms_to_iso(g.created_at),
                        "expires_at": _ms_to_iso(g.expires_at), "state": state, "legs": legs})
        return sorted(out, key=lambda r: str(r["created_at"]), reverse=True)

    def holdings(self) -> list[dict]:
        rows = self.sdk.PortfolioApi(self.api).get_holdings(V).data or []
        tracked = self.tracked()
        nifty = {x.symbol for x in Universe(self.s, self.db).stocks()}
        out = []
        for h in rows:
            sym = _sym(h)
            qty = int(h.quantity or 0) + int(h.t1_quantity or 0)
            if qty <= 0:
                continue
            plan = tracked.get(sym, {})
            out.append({"symbol": sym, "name": h.company_name, "qty": qty, "t1_qty": h.t1_quantity or 0,
                        "avg_price": h.average_price, "last_price": h.last_price,
                        "invested": round((h.average_price or 0) * qty, 2),
                        "value": round((h.last_price or 0) * qty, 2), "pnl": h.pnl,
                        "pnl_pct": round((h.last_price / h.average_price - 1) * 100, 2) if h.average_price else None,
                        "day_change_pct": h.day_change_percentage, "nifty100": sym in nifty,
                        "from_tool": sym in tracked, "stop_loss": plan.get("stop_loss"), "target": plan.get("target"),
                        "gtt_id": plan.get("gtt_id")})
        return sorted(out, key=lambda r: -(r["value"] or 0))

    def positions(self) -> list[dict]:
        rows = self.sdk.PortfolioApi(self.api).get_positions(V).data or []
        return [{"symbol": _sym(p), "product": p.product, "qty": p.quantity, "avg_price": p.average_price,
                 "last_price": p.last_price, "buy_qty": (p.day_buy_quantity or 0) + (p.overnight_buy_quantity or 0),
                 "sell_qty": (p.day_sell_quantity or 0) + (p.overnight_sell_quantity or 0),
                 "pnl": p.pnl, "realised": p.realised, "unrealised": p.unrealised} for p in rows]

    def trades(self) -> list[dict]:
        rows = self.sdk.OrderApi(self.api).get_trade_history(V).data or []
        return [{"trade_id": t.trade_id, "order_id": t.order_id, "time": t.exchange_timestamp or t.order_timestamp,
                 "symbol": _sym(t), "side": t.transaction_type, "qty": t.quantity, "price": t.average_price,
                 "product": t.product} for t in rows]

    # ------------------------------------------------------------- our log
    def live_log(self) -> list[dict]:
        return [o for o in self.db.orders() if o.get("mode") == "live"]

    def tracked(self) -> dict[str, dict]:
        """Symbols the tool bought live and hasn't sold, with their stop / target / GTT."""
        book: dict[str, dict] = {}
        for o in reversed(self.live_log()):  # oldest first
            if o["status"] == "FAILED":
                continue
            if o["action"] == "BUY":
                book[o["symbol"]] = {"qty": int(o["qty"] or 0), "stop_loss": o["stop_loss"], "target": o["target"],
                                     "gtt_id": o["gtt_id"], "order_row": o["id"]}
            elif o["action"] == "SELL":
                book.pop(o["symbol"], None)
        return book

    def sync_orders(self) -> dict:
        """Write each live order's real broker status into our orders table."""
        gtts = {g["gtt_order_id"]: g for g in self.gtt_orders()}
        book = {o["order_id"]: o for o in self.order_book()}
        updated = 0
        for o in self.live_log():
            status = None
            if o["action"] == "BUY" and o.get("gtt_id"):
                g = next((gtts[x] for x in str(o["gtt_id"]).split(",") if x in gtts), None)
                if g:
                    entry = next((leg for leg in g["legs"] if leg["strategy"] == "ENTRY"), {})
                    exit_leg = next((leg for leg in g["legs"] if leg["strategy"] in ("STOPLOSS", "TARGET")
                                     and (leg["status"] or "").upper() == "TRIGGERED"), None)
                    status = f"GTT {g['state']}; entry {entry.get('status') or '?'}"
                    if exit_leg:
                        status += f"; {exit_leg['strategy'].lower()} triggered"
                    if entry.get("order_id") in book:
                        status += f"; order {book[entry['order_id']]['status']}"
                else:
                    status = "GTT not found at Upstox"
            elif o.get("order_id"):
                b = next((book[x] for x in str(o["order_id"]).split(",") if x in book), None)
                status = f"order {b['status']}" if b else "order not in today's book"
            if status and status != o.get("broker_status"):
                self.db.update_order(o["id"], broker_status=status,
                                     synced_at=datetime.now(IST).isoformat(timespec="seconds"))
                updated += 1
        return {"checked": len(self.live_log()), "updated": updated}

class Reconciler:
    """Connection checks + compare this tool's order log with the real Upstox account."""

    def __init__(self, broker: Broker):
        self.broker = broker
        self.s = broker.s

    def tally(self) -> dict:
        b = self.broker
        checks: list[dict] = []

        def probe(name: str, fn: Callable[[], Any], detail: Callable[[Any], str]):
            t0 = time.perf_counter()
            try:
                value = fn()
                checks.append({"check": name, "ok": True, "ms": round((time.perf_counter() - t0) * 1000),
                               "detail": detail(value)})
                return value
            except Exception as exc:
                body = getattr(exc, "body", None) or exc
                checks.append({"check": name, "ok": False, "ms": round((time.perf_counter() - t0) * 1000),
                               "detail": f"{exc.__class__.__name__}: {str(body)[:200]}"})
                return None

        ov = probe("Login / profile", b.overview,
                   lambda v: f"{v['user_name']} ({v['user_id']}) · market {v['market_status']}")
        probe("Funds", lambda: ov, lambda v: f"available ₹{(v or {}).get('available_margin') or 0:,.2f}")
        stocks = Universe(self.s, b.db).stocks()
        client = b.client
        ltp = probe("Live prices (LTP)", lambda: client.ltp([x.upstox_key for x in stocks]),
                    lambda v: f"{len(v)} of {len(stocks)} NIFTY 100 instrument keys priced")
        if ltp is not None and len(ltp) < len(stocks):
            missing = sorted(x.symbol for x in stocks if x.upstox_key not in ltp)
            checks[-1].update(ok=False, detail=checks[-1]["detail"] + f" — missing: {', '.join(missing[:10])}")
        ref = next((x for x in stocks if x.symbol == "RELIANCE"), stocks[0])
        end = datetime.now(IST).date()
        probe("Price history", lambda: client.daily_candles(ref.upstox_key, (end - timedelta(days=10)).isoformat(),
                                                             end.isoformat()),
              lambda v: f"{ref.symbol}: {len(v)} daily candles in the last 10 days")
        book = probe("Order book", b.order_book, lambda v: f"{len(v)} orders today")
        gtts = probe("GTT orders", b.gtt_orders, lambda v: f"{len(v)} GTTs ({sum(g['state'] == 'active' for g in v)} active)")
        holds = probe("Holdings", b.holdings, lambda v: f"{len(v)} holdings")
        probe("Positions", b.positions, lambda v: f"{len(v)} positions today")
        probe("Trades", b.trades, lambda v: f"{len(v)} fills today")

        findings: list[dict] = []

        def add(level, item, detail):
            findings.append({"level": level, "item": item, "detail": detail})

        if holds is not None and gtts is not None:
            held = {h["symbol"]: h for h in holds}
            gtt_ids = {g["gtt_order_id"]: g for g in gtts}
            tracked = b.tracked()
            for sym, t in tracked.items():
                h = held.get(sym)
                ids = [x for x in str(t.get("gtt_id") or "").split(",") if x]
                g = next((gtt_ids[x] for x in ids if x in gtt_ids), None)
                if not h:
                    if g and g["state"] == "active":
                        add("info", sym, "GTT placed but the buy hasn't filled yet (no holding).")
                    else:
                        add("error", sym, f"Our log says we hold {t['qty']} but Upstox shows no holding and no active GTT.")
                    continue
                if h["qty"] != t["qty"]:
                    add("warn", sym, f"Quantity differs: our log {t['qty']} vs Upstox {h['qty']}.")
                if not g:
                    add("error", sym, "Held, but its stop-loss/target GTT is missing at Upstox — the position is unprotected.")
                elif g["state"] != "active":
                    add("warn", sym, f"Held, but its GTT is {g['state']} — check the stop-loss/target.")
                else:
                    add("ok", sym, f"Held {h['qty']} with active GTT {g['gtt_order_id']}.")
            for sym, h in held.items():
                if sym not in tracked:
                    add("info", sym, f"Holding of {h['qty']} not bought through this tool"
                                     f"{' (NIFTY 100)' if h['nifty100'] else ''}.")
            for g in gtts:
                if g["state"] == "active" and g["symbol"] not in tracked:
                    add("info", g["symbol"], f"Active GTT {g['gtt_order_id']} not created by this tool.")
        if book is not None:
            ours = {x for o in b.live_log() for x in str(o.get("order_id") or "").split(",") if x}
            for o in book:
                if o["bucket"] == "rejected":
                    add("error", o["symbol"], f"Order {o['order_id']} rejected: {o['message']}")
                elif o["bucket"] == "pending":
                    add("warn", o["symbol"], f"Order {o['order_id']} still pending ({o['status']}).")
                if o["from_tool"] and o["order_id"] not in ours and o["side"] == "SELL":
                    add("warn", o["symbol"], f"Tool-tagged order {o['order_id']} missing from our log.")
        for o in b.live_log():
            if o["status"] == "FAILED":
                add("error", o["symbol"], f"{o['action']} failed at {o['time']}: {o['message']}")

        if ov is not None and not (ov.get("available_margin") or 0):
            add("warn", "Funds", "Available funds are ₹0 — buys will be blocked until you add money to your Upstox account.")
        ok = all(c["ok"] for c in checks) and not any(f["level"] == "error" for f in findings)
        return {"ok": ok, "checked_at": datetime.now(IST).isoformat(timespec="seconds"),
                "checks": checks, "findings": findings,
                "counts": {lvl: sum(f["level"] == lvl for f in findings) for lvl in ("ok", "info", "warn", "error")}}
