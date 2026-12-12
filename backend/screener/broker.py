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
from datetime import datetime, timedelta
from typing import Any, Callable

from .constants import (
    IST, LOGGER_NAME, ORDER_MODE_LIVE, FindingLevel as L, GttLeg, GttState, OrderBucket, OrderLogStatus, Side,
    ToolStatus, Upstox,
)
from .repositories import Repositories
from .settings import Settings
from .tool_portfolio import HOLDING, ToolPortfolio
from .universe import Universe
from .upstox import UpstoxClient

log = logging.getLogger(LOGGER_NAME)
V = Upstox.API_VERSION

PENDING = Upstox.ORDER_PENDING
BUCKET = {Upstox.ORDER_COMPLETE: OrderBucket.EXECUTED, Upstox.ORDER_REJECTED: OrderBucket.REJECTED,
          Upstox.ORDER_CANCELLED: OrderBucket.CANCELLED}


def _bucket(status: str | None) -> str:
    st = (status or "").lower()
    if st in BUCKET:
        return BUCKET[st]
    return OrderBucket.PENDING if st in PENDING or st else OrderBucket.UNKNOWN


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
        self.repos = Repositories.for_schema(s.db_schema)
        self.client = UpstoxClient(s)
        self.sdk, self.api = self.client.connect()  # raises if not logged in
        self.tool = ToolPortfolio.for_repos(self.repos)

    # ------------------------------------------------------------- views
    def overview(self) -> dict:
        p = self.sdk.UserApi(self.api).get_profile(V).data
        funds = self.sdk.UserApi(self.api).get_user_fund_margin(V).data or {}
        eq = next((funds[k] for k in Upstox.FUNDS_SEGMENTS if funds.get(k)), None)
        market = self.client.market_status(Upstox.EXCHANGE)
        return {
            "user_name": p.user_name, "user_id": p.user_id, "broker": "Upstox",
            "available_margin": getattr(eq, "available_margin", None), "used_margin": getattr(eq, "used_margin", None),
            "market_status": market,
        }

    def order_book(self) -> list[dict]:
        rows = self.sdk.OrderApi(self.api).get_order_book(V).data or []
        tool_ids = self.tool_order_ids()
        out = []
        for o in rows:
            out.append({
                "order_id": o.order_id, "time": o.order_timestamp, "symbol": _sym(o), "side": o.transaction_type,
                "qty": o.quantity, "filled": o.filled_quantity, "pending": o.pending_quantity,
                "price": o.price, "trigger_price": o.trigger_price, "avg_price": o.average_price,
                "order_type": o.order_type, "product": o.product, "status": o.status,
                "bucket": _bucket(o.status), "message": o.status_message, "tag": o.tag,
                "from_tool": (o.tag or "") == Upstox.ORDER_TAG or o.order_id in tool_ids,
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
            ended = Upstox.LEG_ENDED
            if states and states <= ended:
                state = GttState.CANCELLED
            elif Upstox.LEG_TRIGGERED in states and not (states - ended - {Upstox.LEG_TRIGGERED}):
                state = GttState.DONE
            elif Upstox.LEG_FAILED in states:
                state = GttState.FAILED
            else:
                state = GttState.ACTIVE
            out.append({"gtt_order_id": g.gtt_order_id, "symbol": (g.trading_symbol or "").upper(), "qty": g.quantity,
                        "type": g.type, "product": g.product, "created_at": _ms_to_iso(g.created_at),
                        "expires_at": _ms_to_iso(g.expires_at), "state": state, "legs": legs})
        return sorted(out, key=lambda r: str(r["created_at"]), reverse=True)

    def holdings(self) -> list[dict]:
        rows = self.sdk.PortfolioApi(self.api).get_holdings(V).data or []
        owned = self.tool.owned_qty()
        plans = {p["symbol"]: p for p in self.tool.all() if p["status"] in HOLDING}
        nifty = {x.symbol for x in Universe(self.s, self.repos).stocks()}
        out = []
        for h in rows:
            sym = _sym(h)
            qty = int(h.quantity or 0) + int(h.t1_quantity or 0)
            if qty <= 0:
                continue
            plan = plans.get(sym, {})
            tool_qty = min(owned.get(sym, 0), qty)
            out.append({"symbol": sym, "instrument_key": getattr(h, "instrument_token", None), "name": h.company_name, "qty": qty, "t1_qty": h.t1_quantity or 0,
                        "tool_qty": tool_qty, "other_qty": qty - tool_qty,
                        "avg_price": h.average_price, "last_price": h.last_price,
                        "invested": round((h.average_price or 0) * qty, 2),
                        "value": round((h.last_price or 0) * qty, 2), "pnl": h.pnl,
                        "pnl_pct": round((h.last_price / h.average_price - 1) * 100, 2) if h.average_price else None,
                        "day_change_pct": h.day_change_percentage, "nifty100": sym in nifty,
                        "from_tool": tool_qty > 0, "stop_loss": plan.get("stop_loss"), "target": plan.get("target"),
                        "gtt_id": plan.get("gtt_id"), "tool_position_id": plan.get("id")})
        return sorted(out, key=lambda r: -(r["value"] or 0))

    def mf_holdings(self) -> list[dict]:
        """Mutual funds held through Upstox (name, units, NAV, value)."""
        rows = self.sdk.MutualFundApi(self.api).get_mutual_fund_holdings().data or []
        out = []
        for h in rows:
            get = (lambda k: h.get(k)) if isinstance(h, dict) else (lambda k: getattr(h, k, None))
            fund = get("fund")
            if isinstance(fund, dict):
                name = fund.get("name") or fund.get("fund_name") or fund.get("scheme_name") or fund.get("isin")
            else:
                name = fund
            qty = float(get("quantity") or 0)
            if qty <= 0:
                continue
            avg, last = float(get("average_price") or 0), float(get("last_price") or 0)
            out.append({"name": str(name or get("instrument_key") or "Mutual fund"), "qty": qty,
                        "folio": get("folio"), "avg_price": avg, "last_price": last,
                        "invested": round(avg * qty, 2), "value": round(last * qty, 2)})
        return sorted(out, key=lambda r: -r["value"])

    def positions(self) -> list[dict]:
        rows = self.sdk.PortfolioApi(self.api).get_positions(V).data or []
        return [{"symbol": _sym(p), "instrument_key": getattr(p, "instrument_token", None), "product": p.product, "qty": p.quantity, "avg_price": p.average_price,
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
        return [o for o in self.repos.orders.all() if o.get("mode") == ORDER_MODE_LIVE]

    def tool_order_ids(self) -> set[str]:
        ids = set()
        for p in self.tool.all():
            for k in ("entry_order_id", "exit_order_id"):
                ids.update(x for x in str(p.get(k) or "").split(",") if x)
        for o in self.live_log():
            ids.update(x for x in str(o.get("order_id") or "").split(",") if x)
        return ids

    def held_qty(self) -> dict[str, int]:
        """Shares actually in the demat per symbol: holdings (incl. T1) + today's delivery buys."""
        out: dict[str, int] = {}
        for h in self.sdk.PortfolioApi(self.api).get_holdings(V).data or []:
            out[_sym(h)] = out.get(_sym(h), 0) + int(h.quantity or 0) + int(h.t1_quantity or 0)
        for p in self.positions():
            if p["product"] == Upstox.PRODUCT_DELIVERY and (p["qty"] or 0) > 0 and p["symbol"] not in out:
                out[p["symbol"]] = int(p["qty"])
        return out

    def order_status(self, order_id: str) -> dict | None:
        """Status / average fill of any order (not just today's book)."""
        try:
            d = self.sdk.OrderApi(self.api).get_order_status(order_id=order_id).data
        except Exception:
            return None
        return {"status": d.status, "avg_price": d.average_price, "message": d.status_message} if d else None

    def tool_positions(self, sync: bool = True) -> dict:
        """The tool portfolio with live prices and P&L (synced with Upstox first)."""
        changes = self.sync_tool_positions() if sync else []
        rows = self.tool.all()
        open_keys = {}
        uni = {x.symbol: x for x in Universe(self.s, self.repos).stocks()}
        for p in rows:
            if p["status"] in HOLDING and p["symbol"] in uni:
                open_keys[uni[p["symbol"]].upstox_key] = p["symbol"]
        ltp = self.client.ltp(list(open_keys)) if open_keys else {}
        last = {open_keys[k]: v for k, v in ltp.items() if k in open_keys}
        for p in rows:
            p["name"] = uni[p["symbol"]].name if p["symbol"] in uni else ""
            p["instrument_key"] = uni[p["symbol"]].upstox_key if p["symbol"] in uni else None
            entry = p.get("fill_price") or p.get("plan_price")
            p["invested"] = round(entry * p["qty"], 2) if entry else None
            if p["status"] in HOLDING:
                p["ltp"] = last.get(p["symbol"])
                p["unrealized_pnl"] = round((p["ltp"] - entry) * p["qty"], 2) if p["ltp"] and entry else None
        return {"positions": rows, "changes": changes}

    def sync_tool_positions(self) -> list[dict]:
        return self.tool.reconcile(self.gtt_orders(), self.held_qty(), self.order_status)

    def sync_orders(self) -> dict:
        """Write each live order's real broker status into our orders table."""
        gtts = {g["gtt_order_id"]: g for g in self.gtt_orders()}
        book = {o["order_id"]: o for o in self.order_book()}
        updated = 0
        for o in self.live_log():
            status = None
            if o["action"] == Side.BUY and o.get("gtt_id"):
                g = next((gtts[x] for x in str(o["gtt_id"]).split(",") if x in gtts), None)
                if g:
                    entry = next((leg for leg in g["legs"] if leg["strategy"] == GttLeg.ENTRY), {})
                    exit_leg = next((leg for leg in g["legs"] if leg["strategy"] in (GttLeg.STOPLOSS, GttLeg.TARGET)
                                     and (leg["status"] or "").upper() == Upstox.LEG_TRIGGERED), None)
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
                self.repos.orders.update(o["id"], broker_status=status,
                                     synced_at=datetime.now(IST).isoformat(timespec="seconds"))
                updated += 1
        changes = self.sync_tool_positions()
        return {"checked": len(self.live_log()), "updated": updated, "tool_position_changes": len(changes)}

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
        stocks = Universe(self.s, b.repos).stocks()
        client = b.client
        ltp = probe("Live prices (LTP)", lambda: client.ltp([x.upstox_key for x in stocks]),
                    lambda v: f"{len(v)} of {len(stocks)} NIFTY 100 instrument keys priced")
        if ltp is not None and len(ltp) < len(stocks):
            missing = sorted(x.symbol for x in stocks if x.upstox_key not in ltp)
            checks[-1].update(ok=False, detail=checks[-1]["detail"] + f" — missing: {', '.join(missing[:10])}")
        ref = stocks[0]  # any stock proves the history API works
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
            b.sync_tool_positions()
            held = {h["symbol"]: h for h in holds}
            gtt_ids = {g["gtt_order_id"]: g for g in gtts}
            tool_gtts = set()
            for t in b.tool.active():
                sym = t["symbol"]
                ids = [x for x in str(t.get("gtt_id") or "").split(",") if x]
                tool_gtts.update(ids)
                g = next((gtt_ids[x] for x in ids if x in gtt_ids), None)
                total = held[sym]["qty"] if sym in held else 0
                if t["status"] == ToolStatus.PENDING:
                    add(L.INFO, sym, f"Tool buy of {t['qty']} waiting to fill (GTT {t.get('gtt_id')}).")
                    continue
                if total < t["qty"]:
                    add(L.ERROR, sym, f"Tool owns {t['qty']} but the demat has only {total} — shares were sold outside the tool?")
                    continue
                other = total - t["qty"]
                split = f" (+{other} bought outside the tool, tracked separately)" if other else ""
                if not g:
                    add(L.ERROR, sym, f"Tool position of {t['qty']}{split} has no stop-loss/target GTT at Upstox — unprotected.")
                elif g["state"] != GttState.ACTIVE:
                    add(L.WARN, sym, f"Tool position of {t['qty']}{split}: its GTT is {g['state']} — check the stop-loss/target.")
                else:
                    add(L.OK, sym, f"Tool position of {t['qty']}{split} with active GTT {g['gtt_order_id']}.")
            owned = b.tool.owned_qty()
            for sym, h in held.items():
                other = h["qty"] - owned.get(sym, 0)
                if other > 0 and sym not in owned:
                    add(L.INFO, sym, f"Holding of {other} bought outside this tool{' (NIFTY 100)' if h['nifty100'] else ''}.")
            for g in gtts:
                if g["state"] == GttState.ACTIVE and g["gtt_order_id"] not in tool_gtts:
                    add(L.INFO, g["symbol"], f"Active GTT {g['gtt_order_id']} not created by this tool.")
        if book is not None:
            ours = b.tool_order_ids()
            for o in book:
                if o["bucket"] == OrderBucket.REJECTED:
                    add(L.ERROR, o["symbol"], f"Order {o['order_id']} rejected: {o['message']}")
                elif o["bucket"] == OrderBucket.PENDING:
                    add(L.WARN, o["symbol"], f"Order {o['order_id']} still pending ({o['status']}).")
                if o["tag"] == Upstox.ORDER_TAG and o["order_id"] not in ours:
                    add(L.WARN, o["symbol"], f"Tool-tagged order {o['order_id']} missing from our log.")
        for o in b.live_log():
            if o["status"] == OrderLogStatus.FAILED:
                add(L.ERROR, o["symbol"], f"{o['action']} failed at {o['time']}: {o['message']}")

        if ov is not None and not (ov.get("available_margin") or 0):
            add(L.WARN, "Funds", "Available funds are ₹0 — buys will be blocked until you add money to your Upstox account.")
        ok = all(c["ok"] for c in checks) and not any(f["level"] == L.ERROR for f in findings)
        return {"ok": ok, "checked_at": datetime.now(IST).isoformat(timespec="seconds"),
                "checks": checks, "findings": findings,
                "counts": {lvl.value: sum(f["level"] == lvl for f in findings) for lvl in L}}
