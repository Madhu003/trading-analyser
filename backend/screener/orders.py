"""
Orders with guardrails — never automatic.

Flow (enforced here, not just in the UI):
  1. preview(...)  -> full plan + every guardrail check + a one-time confirm token
                      (no token if any blocking check fails)
  2. the UI shows it all in a confirmation popup
  3. place(token)  -> executes exactly the previewed plan; the token is single-use and
                      expires after TOKEN_TTL seconds

Nothing else in the app (screener, backtest, CLI, cron) imports this module, so there is
no code path that can place an order without a human confirming it.

Modes (config.yaml → trading_mode, not changeable from the UI):
  paper : simulated fills at the previewed price, logged to the sheet's Orders tab
  live  : real Upstox orders
          BUY  = one GTT "MULTIPLE" order: ENTRY (buy now) + STOPLOSS + TARGET legs, delivery (D)
                 — whichever exit triggers first, the other is cancelled (like Zerodha GTT OCO)
          SELL = cancel that GTT, then a market sell of the holding ("clear")
"""
from __future__ import annotations

import hashlib
import json
import logging
import secrets
import time
from datetime import datetime, timedelta, timezone

from .settings import Settings
from .universe import load_universe
from .upstox import UpstoxClient

log = logging.getLogger("screener")

ORDERS_TAB = "Orders"
ORDER_HEADER = ["time", "mode", "action", "symbol", "qty", "price", "stop_loss", "target", "value",
                "status", "order_id", "gtt_id", "message"]
TOKEN_TTL = 120
IST = timezone(timedelta(hours=5, minutes=30))

_tokens: dict[str, tuple[float, dict]] = {}
_memory_log: list[dict] = []  # used only when the Google Sheet isn't connected


class OrderError(RuntimeError):
    pass


def _now() -> datetime:
    return datetime.now(IST)


class OrderService:
    def __init__(self, s: Settings):
        self.s = s
        self.live = s.trading_mode == "live"
        try:
            from .store import connect

            self.store = connect(s)
        except Exception as exc:  # StoreError or network
            log.info("[ORDERS] sheet not connected (%s) — order log kept in memory", exc)
            self.store = None

    # ------------------------------------------------------------- log
    def orders(self) -> list[dict]:
        rows = self.store.load_table(ORDERS_TAB) if self.store else list(_memory_log)
        return sorted(rows, key=lambda r: str(r.get("time")), reverse=True)

    def _record(self, row: dict):
        row = {"time": _now().isoformat(timespec="seconds"), "mode": self.s.trading_mode, **row}
        if self.store:
            self.store.append_rows(ORDERS_TAB, ORDER_HEADER, [[row.get(k) for k in ORDER_HEADER]])
        else:
            _memory_log.append(row)

    # ------------------------------------------------------------- positions
    def positions(self) -> list[dict]:
        """Live: Upstox holdings. Paper: net of filled paper orders in the log."""
        log_rows = self.orders()
        gtt_by_symbol = {}
        for r in reversed(log_rows):  # oldest first, latest wins
            if r.get("action") == "BUY" and r.get("gtt_id"):
                gtt_by_symbol[r["symbol"]] = r
        if self.live:
            sdk, api = UpstoxClient(self.s)._client()
            data = sdk.PortfolioApi(api).get_holdings("2.0").data or []
            out = []
            for h in data:
                sym = h.trading_symbol or h.tradingsymbol
                if not h.quantity:
                    continue
                plan = gtt_by_symbol.get(sym, {})
                out.append({"symbol": sym, "qty": h.quantity, "avg_price": h.average_price,
                            "last_price": h.last_price, "pnl": h.pnl, "stop_loss": plan.get("stop_loss"),
                            "target": plan.get("target"), "gtt_id": plan.get("gtt_id"), "source": "upstox"})
            return out
        book: dict[str, dict] = {}
        for r in reversed(log_rows):
            if r.get("mode") != "paper" or r.get("status") != "PAPER_FILLED":
                continue
            p = book.setdefault(r["symbol"], {"symbol": r["symbol"], "qty": 0, "cost": 0.0})
            if r["action"] == "BUY":
                p["qty"] += int(r["qty"])
                p["cost"] += float(r["qty"]) * float(r["price"])
                p.update(stop_loss=r.get("stop_loss"), target=r.get("target"), gtt_id=r.get("gtt_id"),
                         opened=r.get("time"))
            else:
                if p["qty"]:
                    p["cost"] -= p["cost"] / p["qty"] * int(r["qty"])
                p["qty"] -= int(r["qty"])
        out = []
        for p in book.values():
            if p["qty"] > 0:
                out.append({"symbol": p["symbol"], "qty": p["qty"], "avg_price": round(p["cost"] / p["qty"], 2),
                            "last_price": None, "pnl": None, "stop_loss": p.get("stop_loss"),
                            "target": p.get("target"), "gtt_id": p.get("gtt_id"), "opened": p.get("opened"),
                            "source": "paper"})
        return out

    # ------------------------------------------------------------- checks
    def _market_open(self) -> tuple[bool, str]:
        if self.s.has_upstox_token:
            try:
                sdk, api = UpstoxClient(self.s)._client()
                st = sdk.MarketHolidaysAndTimingsApi(api).get_market_status("NSE").data.status
                return st == "NORMAL_OPEN", f"NSE status: {st}"
            except Exception as exc:
                log.info("[ORDERS] market status failed: %s", exc)
        n = _now()
        open_ = n.weekday() < 5 and (9, 15) <= (n.hour, n.minute) < (15, 30)
        return open_, f"{n:%a %H:%M} IST — NSE hours are Mon–Fri 09:15–15:30 (holidays not checked)"

    def _ltp(self, key: str) -> float | None:
        if not self.s.has_upstox_token:
            return None
        try:
            return UpstoxClient(self.s).ltp([key]).get(key)
        except Exception as exc:
            log.info("[ORDERS] LTP failed: %s", exc)
            return None

    def _common_checks(self, symbol: str, checks: list):
        today = _now().date().isoformat()
        log_rows = self.orders()
        todays = [r for r in log_rows if str(r.get("time", "")).startswith(today) and r.get("status") != "FAILED"]
        checks.append(("Orders today", len(todays) < self.s.max_orders_per_day, True,
                       f"{len(todays)} of {self.s.max_orders_per_day} allowed per day"))
        cutoff = _now() - timedelta(minutes=self.s.duplicate_window_min)
        recent = [r for r in log_rows if r.get("symbol") == symbol and r.get("status") != "FAILED"
                  and datetime.fromisoformat(str(r["time"])) > cutoff]
        checks.append(("No duplicate", not recent, True,
                       f"no order for {symbol} in the last {self.s.duplicate_window_min} min" if not recent
                       else f"{symbol} was already ordered at {recent[0]['time']}"))
        open_, detail = self._market_open()
        checks.append(("Market open", open_, self.live, detail + ("" if self.live else " (paper: not enforced)")))
        if self.live:
            checks.append(("Upstox connected", self.s.has_upstox_token, True,
                           "logged in" if self.s.has_upstox_token else "log in to Upstox first"))

    # ------------------------------------------------------------- preview
    def preview(self, action: str, symbol: str, qty: int | None = None, price: float | None = None,
                stop_loss: float | None = None, target: float | None = None) -> dict:
        action, symbol = action.upper(), symbol.upper()
        if action not in ("BUY", "SELL"):
            raise OrderError("action must be BUY or SELL")
        stock = next((x for x in load_universe(self.s) if x.symbol == symbol), None)
        checks: list[tuple[str, bool, bool, str]] = []  # (name, ok, blocking, detail)
        checks.append(("NIFTY 100 stock", stock is not None, True, f"{symbol} is{'' if stock else ' not'} in NIFTY 100"))
        if not stock:
            return self._finish(action, symbol, {}, checks)

        ltp = self._ltp(stock.upstox_key)
        if self.live and ltp is None:
            checks.append(("Live price", False, True, "couldn't fetch the live price from Upstox"))
        live_price = ltp or price
        if price and ltp:
            diff = abs(ltp / price - 1) * 100
            checks.append(("Price unchanged", diff <= self.s.price_tolerance_pct, self.live,
                           f"plan ₹{price:,.2f} vs live ₹{ltp:,.2f} ({diff:.1f}% apart, limit {self.s.price_tolerance_pct}%)"))
        if not live_price:
            raise OrderError("No price available — run the screen first or connect Upstox")

        positions = self.positions()
        held = next((p for p in positions if p["symbol"] == symbol), None)

        if action == "BUY":
            qty = int(qty or 0)
            value = round(qty * live_price, 2)
            stop_loss = round(float(stop_loss), 2) if stop_loss else round(live_price * (1 - self.s.stop_loss_pct / 100), 2)
            target = round(float(target), 2) if target else round(live_price * (1 + self.s.target_pct / 100), 2)
            checks += [
                ("Quantity", qty >= 1, True, f"{qty} shares"),
                ("Order value cap", value <= self.s.max_order_value, True,
                 f"₹{value:,.2f} vs cap ₹{self.s.max_order_value:,.0f} (config.yaml max_order_value)"),
                ("Stop below price", stop_loss < live_price, True, f"stop ₹{stop_loss:,.2f} < price ₹{live_price:,.2f}"),
                ("Target above price", target > live_price, True, f"target ₹{target:,.2f} > price ₹{live_price:,.2f}"),
                ("Portfolio size", len(positions) < self.s.max_open_positions, True,
                 f"{len(positions)} of {self.s.max_open_positions} positions open"),
                ("Not already held", held is None, True,
                 f"you already hold {held['qty']} {symbol}" if held else f"no existing {symbol} position"),
            ]
            plan = {"qty": qty, "price": round(live_price, 2), "stop_loss": stop_loss, "target": target,
                    "value": value, "max_loss": round(qty * (stop_loss - live_price), 2),
                    "potential_gain": round(qty * (target - live_price), 2),
                    "instrument_key": stock.upstox_key, "name": stock.name}
        else:
            hold_qty = int(held["qty"]) if held else 0
            qty = int(qty or hold_qty)
            checks += [
                ("Position exists", held is not None, True, f"holding {hold_qty} {symbol}" if held else f"no {symbol} holding"),
                ("Quantity", 1 <= qty <= hold_qty, True, f"sell {qty} of {hold_qty}"),
            ]
            plan = {"qty": qty, "price": round(live_price, 2), "value": round(qty * live_price, 2),
                    "gtt_id": held.get("gtt_id") if held else None,
                    "avg_price": held.get("avg_price") if held else None,
                    "instrument_key": stock.upstox_key, "name": stock.name}
            if held and held.get("avg_price"):
                plan["pnl_estimate"] = round(qty * (live_price - float(held["avg_price"])), 2)

        self._common_checks(symbol, checks)
        return self._finish(action, symbol, plan, checks)

    def _finish(self, action, symbol, plan, checks) -> dict:
        out_checks = [{"check": n, "ok": bool(ok), "blocking": bool(b), "detail": d} for n, ok, b, d in checks]
        blocked = [c["check"] for c in out_checks if c["blocking"] and not c["ok"]]
        preview = {"mode": self.s.trading_mode, "action": action, "symbol": symbol, "plan": plan,
                   "checks": out_checks, "blocked_by": blocked, "steps": self._steps(action, plan)}
        if not blocked:
            token = secrets.token_urlsafe(24)
            digest = hashlib.sha256(json.dumps([action, symbol, plan], sort_keys=True).encode()).hexdigest()
            _tokens[token] = (time.time() + TOKEN_TTL, {**preview, "digest": digest})
            preview.update(confirm_token=token, expires_in=TOKEN_TTL)
        return preview

    def _steps(self, action, plan) -> list[str]:
        if not plan:
            return []
        if action == "BUY":
            if self.live:
                return [f"Upstox GTT (MULTIPLE, delivery): ENTRY buy {plan['qty']} now at market (~₹{plan['price']:,.2f})",
                        f"STOPLOSS leg: sell all if price falls to ₹{plan['stop_loss']:,.2f}",
                        f"TARGET leg: sell all if price reaches ₹{plan['target']:,.2f}",
                        "Whichever exit triggers first cancels the other"]
            return [f"PAPER: record a buy of {plan['qty']} at ₹{plan['price']:,.2f} with SL ₹{plan['stop_loss']:,.2f} "
                    f"and target ₹{plan['target']:,.2f} in the sheet's Orders tab — no real order"]
        if self.live:
            return [f"Cancel GTT {plan.get('gtt_id') or '(none found for this stock)'}",
                    f"Market SELL {plan['qty']} (delivery) at ~₹{plan['price']:,.2f}"]
        return [f"PAPER: record a sell of {plan['qty']} at ₹{plan['price']:,.2f} — no real order"]

    # ------------------------------------------------------------- place
    def place(self, token: str) -> dict:
        item = _tokens.pop(token, None)
        if not item:
            raise OrderError("Confirmation expired or already used — preview the order again")
        expires, pv = item
        if time.time() > expires:
            raise OrderError("Confirmation expired — preview the order again")
        if pv["mode"] != self.s.trading_mode:
            raise OrderError("trading_mode changed since the preview — preview again")
        action, symbol, plan = pv["action"], pv["symbol"], pv["plan"]
        row = {"action": action, "symbol": symbol, "qty": plan["qty"], "price": plan["price"],
               "stop_loss": plan.get("stop_loss"), "target": plan.get("target"), "value": plan["value"]}

        if not self.live:
            row.update(status="PAPER_FILLED", gtt_id=f"PAPER-{secrets.token_hex(4)}" if action == "BUY" else None,
                       message="simulated — no real order")
            self._record(row)
            return {**row, "mode": "paper"}

        sdk, api = UpstoxClient(self.s)._client()
        orders = sdk.OrderApiV3(api)
        try:
            if action == "BUY":
                body = sdk.GttPlaceOrderRequest(
                    type="MULTIPLE", quantity=plan["qty"], product="D", instrument_token=plan["instrument_key"],
                    transaction_type="BUY", rules=[
                        sdk.GttRule(strategy="ENTRY", trigger_type="IMMEDIATE", trigger_price=plan["price"]),
                        sdk.GttRule(strategy="TARGET", trigger_type="IMMEDIATE", trigger_price=plan["target"]),
                        sdk.GttRule(strategy="STOPLOSS", trigger_type="IMMEDIATE", trigger_price=plan["stop_loss"]),
                    ])
                resp = orders.place_gtt_order(body)
                ids = (resp.data.gtt_order_ids if resp and resp.data else None) or []
                row.update(status="GTT_PLACED", gtt_id=",".join(ids), message="buy + SL + target GTT placed")
            else:
                msgs = []
                if plan.get("gtt_id") and not str(plan["gtt_id"]).startswith("PAPER"):
                    for gid in str(plan["gtt_id"]).split(","):
                        orders.cancel_gtt_order(sdk.GttCancelOrderRequest(gtt_order_id=gid))
                    msgs.append(f"cancelled GTT {plan['gtt_id']}")
                body = sdk.PlaceOrderV3Request(
                    quantity=plan["qty"], product="D", validity="DAY", price=0.0, tag="52wh",
                    instrument_token=plan["instrument_key"], order_type="MARKET", transaction_type="SELL",
                    disclosed_quantity=0, trigger_price=0.0, is_amo=False, slice=True)
                resp = orders.place_order(body)
                ids = (resp.data.order_ids if resp and resp.data else None) or []
                msgs.append("market sell placed")
                row.update(status="SELL_PLACED", order_id=",".join(ids), gtt_id=plan.get("gtt_id"),
                           message="; ".join(msgs))
        except Exception as exc:
            body = getattr(exc, "body", None)
            row.update(status="FAILED", message=f"{exc.__class__.__name__}: {body or exc}"[:500])
            self._record(row)
            raise OrderError(f"Upstox rejected the order: {row['message']}") from exc
        self._record(row)
        return {**row, "mode": "live"}
