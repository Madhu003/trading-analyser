"""
Real Upstox orders — never automatic.

Flow (enforced here, not just in the UI):
  1. OrderService.preview(...)  -> full plan + every guardrail check + a one-time confirm token
                                   (no token if any blocking check fails)
  2. the UI shows it all in a confirmation popup
  3. OrderService.place(token)  -> sends exactly the previewed order to Upstox; the token is
                                   single-use and expires after ConfirmationTokens.TTL seconds

Nothing else in the app (screener, backtest, CLI, cron) uses this module, so no code path can
place an order without a human confirming it.

  BUY  = one Upstox GTT "MULTIPLE" order: ENTRY (buy now) + STOPLOSS + TARGET legs, delivery (D)
         — whichever exit triggers first, the other is cancelled (like a Zerodha GTT OCO)
  SELL = cancel that GTT, then a market sell of the holding ("clear")
"""
from __future__ import annotations

import hashlib
import json
import logging
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .db import Database
from .settings import Settings
from .universe import Stock, Universe
from .upstox import UpstoxClient

log = logging.getLogger("screener")
IST = timezone(timedelta(hours=5, minutes=30))


def now_ist() -> datetime:
    return datetime.now(IST)


class OrderError(RuntimeError):
    pass


@dataclass
class Check:
    name: str
    ok: bool
    blocking: bool
    detail: str

    def to_dict(self) -> dict:
        return {"check": self.name, "ok": bool(self.ok), "blocking": bool(self.blocking), "detail": self.detail}


class ConfirmationTokens:
    """One-time tokens binding a confirmation popup to exactly one previewed order."""

    TTL = 120
    _store: dict[str, tuple[float, dict]] = {}  # process-wide

    @classmethod
    def issue(cls, preview: dict) -> str:
        token = secrets.token_urlsafe(24)
        digest = hashlib.sha256(json.dumps([preview["action"], preview["symbol"], preview["plan"]],
                                           sort_keys=True).encode()).hexdigest()
        cls._store[token] = (time.time() + cls.TTL, {**preview, "digest": digest})
        return token

    @classmethod
    def redeem(cls, token: str) -> dict:
        item = cls._store.pop(token, None)
        if not item:
            raise OrderError("Confirmation expired or already used — preview the order again")
        expires, preview = item
        if time.time() > expires:
            raise OrderError("Confirmation expired — preview the order again")
        return preview


class OrderGuardrails:
    """Server-side checks that run before any order can be confirmed."""

    def __init__(self, settings: Settings, db: Database, client: UpstoxClient):
        self.s, self.db, self.client = settings, db, client

    def market_open(self) -> Check:
        try:
            st = self.client.market_status("NSE")
            return Check("Market open", st == "NORMAL_OPEN", True, f"NSE status: {st}")
        except Exception as exc:
            n = now_ist()
            open_ = n.weekday() < 5 and (9, 15) <= (n.hour, n.minute) < (15, 30)
            return Check("Market open", open_, True,
                         f"{n:%a %H:%M} IST — NSE hours are Mon–Fri 09:15–15:30 (status call failed: {exc.__class__.__name__})")

    def daily_limit(self) -> Check:
        today = now_ist().date().isoformat()
        n = sum(1 for r in self.db.orders() if str(r.get("time", "")).startswith(today) and r.get("status") != "FAILED")
        return Check("Orders today", n < self.s.max_orders_per_day, True, f"{n} of {self.s.max_orders_per_day} allowed per day")

    def no_duplicate(self, symbol: str) -> Check:
        cutoff = now_ist() - timedelta(minutes=self.s.duplicate_window_min)
        recent = [r for r in self.db.orders() if r.get("symbol") == symbol and r.get("status") != "FAILED"
                  and datetime.fromisoformat(str(r["time"])) > cutoff]
        return Check("No duplicate", not recent, True,
                     f"no order for {symbol} in the last {self.s.duplicate_window_min} min" if not recent
                     else f"{symbol} was already ordered at {recent[0]['time']}")

    def price_unchanged(self, plan_price: float, ltp: float) -> Check:
        diff = abs(ltp / plan_price - 1) * 100
        return Check("Price unchanged", diff <= self.s.price_tolerance_pct, True,
                     f"plan ₹{plan_price:,.2f} vs live ₹{ltp:,.2f} ({diff:.1f}% apart, limit {self.s.price_tolerance_pct}%)")

    def funds(self, value: float) -> Check:
        try:
            from .broker import Broker

            avail = Broker(self.s).overview().get("available_margin") or 0.0
            return Check("Funds available", value <= avail, True,
                         f"order ₹{value:,.2f} vs available ₹{avail:,.2f} in your Upstox account")
        except Exception as exc:
            return Check("Funds available", False, True, f"couldn't read funds: {exc.__class__.__name__}")

    def buy_checks(self, symbol: str, qty: int, price: float, value: float, stop: float, target: float,
                   positions: list[dict]) -> list[Check]:
        held = next((p for p in positions if p["symbol"] == symbol), None)
        return [
            Check("Quantity", qty >= 1, True, f"{qty} shares"),
            Check("Order value cap", value <= self.s.max_order_value, True,
                  f"₹{value:,.2f} vs cap ₹{self.s.max_order_value:,.0f} (config.yaml max_order_value)"),
            Check("Stop below price", stop < price, True, f"stop ₹{stop:,.2f} < price ₹{price:,.2f}"),
            Check("Target above price", target > price, True, f"target ₹{target:,.2f} > price ₹{price:,.2f}"),
            Check("Portfolio size", len(positions) < self.s.max_open_positions, True,
                  f"{len(positions)} of {self.s.max_open_positions} positions open"),
            Check("Not already held", held is None, True,
                  f"you already hold {held['qty']} {symbol}" if held else f"no existing {symbol} position"),
            self.funds(value),
        ]

    def common(self, symbol: str) -> list[Check]:
        return [self.daily_limit(), self.no_duplicate(symbol), self.market_open()]


class UpstoxOrderExecutor:
    """Sends confirmed orders to Upstox."""

    TAG = "52wh"

    def __init__(self, client: UpstoxClient):
        self.client = client

    def buy_with_gtt(self, plan: dict) -> dict:
        sdk, api = self.client.connect()
        body = sdk.GttPlaceOrderRequest(
            type="MULTIPLE", quantity=plan["qty"], product="D", instrument_token=plan["instrument_key"],
            transaction_type="BUY", rules=[
                sdk.GttRule(strategy="ENTRY", trigger_type="IMMEDIATE", trigger_price=plan["price"]),
                sdk.GttRule(strategy="TARGET", trigger_type="IMMEDIATE", trigger_price=plan["target"]),
                sdk.GttRule(strategy="STOPLOSS", trigger_type="IMMEDIATE", trigger_price=plan["stop_loss"]),
            ])
        resp = sdk.OrderApiV3(api).place_gtt_order(body)
        ids = (resp.data.gtt_order_ids if resp and resp.data else None) or []
        return {"status": "GTT_PLACED", "gtt_id": ",".join(ids), "message": "buy + SL + target GTT placed"}

    def sell_and_clear(self, plan: dict) -> dict:
        sdk, api = self.client.connect()
        orders = sdk.OrderApiV3(api)
        msgs = []
        if plan.get("gtt_id"):
            for gid in str(plan["gtt_id"]).split(","):
                orders.cancel_gtt_order(sdk.GttCancelOrderRequest(gtt_order_id=gid))
            msgs.append(f"cancelled GTT {plan['gtt_id']}")
        body = sdk.PlaceOrderV3Request(
            quantity=plan["qty"], product="D", validity="DAY", price=0.0, tag=self.TAG,
            instrument_token=plan["instrument_key"], order_type="MARKET", transaction_type="SELL",
            disclosed_quantity=0, trigger_price=0.0, is_amo=False, slice=True)
        resp = orders.place_order(body)
        ids = (resp.data.order_ids if resp and resp.data else None) or []
        msgs.append("market sell placed")
        return {"status": "SELL_PLACED", "order_id": ",".join(ids), "gtt_id": plan.get("gtt_id"),
                "message": "; ".join(msgs)}


class OrderService:
    """Preview -> confirm -> place, plus the order log and current positions."""

    def __init__(self, settings: Settings):
        self.s = settings
        self.db = Database.open(settings.db_file)
        self.client = UpstoxClient(settings)
        self.universe = Universe(settings, self.db)
        self.guardrails = OrderGuardrails(settings, self.db, self.client)
        self.executor = UpstoxOrderExecutor(self.client)

    # ------------------------------------------------------------ log & positions
    def orders(self) -> list[dict]:
        return self.db.orders()

    def _record(self, row: dict) -> None:
        self.db.add_order({"time": now_ist().isoformat(timespec="seconds"), "mode": "live", **row})

    def positions(self) -> list[dict]:
        """Upstox holdings (incl. T1) + today's delivery buys, with the stop/target this tool placed."""
        from .broker import Broker

        plans = {}
        for r in reversed(self.orders()):  # oldest first, latest wins
            if r.get("action") == "BUY" and r.get("gtt_id"):
                plans[r["symbol"]] = r
        br = Broker(self.s)
        out = {h["symbol"]: {**h, "source": "upstox"} for h in br.holdings()}
        for p in br.positions():  # today's delivery buys show here until they settle
            if p["product"] == "D" and (p["qty"] or 0) > 0 and p["symbol"] not in out:
                plan = plans.get(p["symbol"], {})
                out[p["symbol"]] = {"symbol": p["symbol"], "qty": p["qty"], "avg_price": p["avg_price"],
                                    "last_price": p["last_price"], "pnl": p["pnl"], "stop_loss": plan.get("stop_loss"),
                                    "target": plan.get("target"), "gtt_id": plan.get("gtt_id"), "source": "upstox"}
        return list(out.values())

    # ------------------------------------------------------------ preview
    def preview(self, action: str, symbol: str, qty: int | None = None, price: float | None = None,
                stop_loss: float | None = None, target: float | None = None) -> dict:
        action, symbol = action.upper(), symbol.upper()
        if action not in ("BUY", "SELL"):
            raise OrderError("action must be BUY or SELL")
        stock = self.universe.get(symbol)
        checks = [Check("NIFTY 100 stock", stock is not None, True, f"{symbol} is{'' if stock else ' not'} in NIFTY 100")]
        if not stock:
            return self._finish(action, symbol, {}, checks)
        checks.append(Check("Upstox connected", self.s.has_upstox_token, True,
                            "logged in" if self.s.has_upstox_token else "log in to Upstox first"))
        ltp = self._ltp(stock)
        if ltp is None:
            checks.append(Check("Live price", False, True, "couldn't fetch the live price from Upstox"))
        elif price:
            checks.append(self.guardrails.price_unchanged(price, ltp))
        live_price = ltp or price
        if not live_price:
            raise OrderError("No price available — connect Upstox")

        positions = self.positions()
        if action == "BUY":
            plan, more = self._buy_plan(stock, int(qty or 0), live_price, stop_loss, target, positions)
        else:
            plan, more = self._sell_plan(stock, qty, live_price, positions)
        checks += more + self.guardrails.common(symbol)
        return self._finish(action, symbol, plan, checks)

    def _ltp(self, stock: Stock) -> float | None:
        if not self.s.has_upstox_token:
            return None
        try:
            return self.client.ltp([stock.upstox_key]).get(stock.upstox_key)
        except Exception as exc:
            log.info("[ORDERS] LTP failed: %s", exc)
            return None

    def _buy_plan(self, stock: Stock, qty: int, price: float, stop_loss, target, positions):
        value = round(qty * price, 2)
        stop_loss = round(float(stop_loss), 2) if stop_loss else round(price * (1 - self.s.stop_loss_pct / 100), 2)
        target = round(float(target), 2) if target else round(price * (1 + self.s.target_pct / 100), 2)
        checks = self.guardrails.buy_checks(stock.symbol, qty, price, value, stop_loss, target, positions)
        plan = {"qty": qty, "price": round(price, 2), "stop_loss": stop_loss, "target": target, "value": value,
                "max_loss": round(qty * (stop_loss - price), 2), "potential_gain": round(qty * (target - price), 2),
                "instrument_key": stock.upstox_key, "name": stock.name}
        return plan, checks

    def _sell_plan(self, stock: Stock, qty, price: float, positions):
        held = next((p for p in positions if p["symbol"] == stock.symbol), None)
        hold_qty = int(held["qty"]) if held else 0
        qty = int(qty or hold_qty)
        checks = [
            Check("Position exists", held is not None, True,
                  f"holding {hold_qty} {stock.symbol}" if held else f"no {stock.symbol} holding"),
            Check("Quantity", 1 <= qty <= hold_qty, True, f"sell {qty} of {hold_qty}"),
        ]
        plan = {"qty": qty, "price": round(price, 2), "value": round(qty * price, 2),
                "gtt_id": held.get("gtt_id") if held else None, "avg_price": held.get("avg_price") if held else None,
                "instrument_key": stock.upstox_key, "name": stock.name}
        if held and held.get("avg_price"):
            plan["pnl_estimate"] = round(qty * (price - float(held["avg_price"])), 2)
        return plan, checks

    def _finish(self, action: str, symbol: str, plan: dict, checks: list[Check]) -> dict:
        out = [c.to_dict() for c in checks]
        blocked = [c["check"] for c in out if c["blocking"] and not c["ok"]]
        preview = {"mode": "live", "action": action, "symbol": symbol, "plan": plan, "checks": out,
                   "blocked_by": blocked, "steps": self._steps(action, plan)}
        if not blocked:
            preview.update(confirm_token=ConfirmationTokens.issue(preview), expires_in=ConfirmationTokens.TTL)
        return preview

    @staticmethod
    def _steps(action: str, plan: dict) -> list[str]:
        if not plan:
            return []
        if action == "BUY":
            return [f"Upstox GTT (MULTIPLE, delivery): ENTRY buy {plan['qty']} now at market (~₹{plan['price']:,.2f})",
                    f"STOPLOSS leg: sell all if price falls to ₹{plan['stop_loss']:,.2f}",
                    f"TARGET leg: sell all if price reaches ₹{plan['target']:,.2f}",
                    "Whichever exit triggers first cancels the other"]
        return [f"Cancel GTT {plan.get('gtt_id') or '(none found for this stock)'}",
                f"Market SELL {plan['qty']} (delivery) at ~₹{plan['price']:,.2f}"]

    # ------------------------------------------------------------ place
    def place(self, token: str) -> dict:
        pv = ConfirmationTokens.redeem(token)
        action, symbol, plan = pv["action"], pv["symbol"], pv["plan"]
        row = {"action": action, "symbol": symbol, "qty": plan["qty"], "price": plan["price"],
               "stop_loss": plan.get("stop_loss"), "target": plan.get("target"), "value": plan["value"]}
        try:
            row.update(self.executor.buy_with_gtt(plan) if action == "BUY" else self.executor.sell_and_clear(plan))
        except Exception as exc:
            body = getattr(exc, "body", None)
            row.update(status="FAILED", message=f"{exc.__class__.__name__}: {body or exc}"[:500])
            self._record(row)
            raise OrderError(f"Upstox rejected the order: {row['message']}") from exc
        self._record(row)
        return {**row, "mode": "live"}
