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
from datetime import datetime, timedelta

from .constants import (
    IST, LOGGER_NAME, NSE_CLOSE, NSE_OPEN, ORDER_MODE_LIVE, ORDER_MODE_PAPER, ExitReason, GttLeg, Limits, OrderLogStatus,
    Side, ToolStatus, Upstox,
)
from .repositories import OrderRepository, Repositories
from .settings import Settings
from .tool_portfolio import ToolPortfolio
from .universe import Stock, Universe
from .upstox import UpstoxClient

log = logging.getLogger(LOGGER_NAME)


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


# NSE equity tick sizes by price band (rupees). Each one divides the next, so a price on a coarser tick is
# always valid on a finer one: ticks are picked for 25% above the price, in case the stock's band (set from
# an earlier closing price) is higher than today's price suggests.
EQUITY_TICKS = ((250, 0.01), (1_000, 0.05), (5_000, 0.10), (10_000, 0.50), (20_000, 1.00))


def equity_tick(price: float) -> float:
    ref = price * 1.25
    return next((t for limit, t in EQUITY_TICKS if ref < limit), 5.00)


def to_tick(price: float, tick: float) -> float:
    """Nearest multiple of the tick (Upstox rejects any other price)."""
    return round(round(price / tick) * tick, 2)


class ConfirmationTokens:
    """One-time tokens binding a confirmation popup to exactly one previewed order."""

    TTL = Limits.CONFIRM_TOKEN_TTL_SECONDS
    _store: dict[str, tuple[float, dict]] = {}  # process-wide

    @classmethod
    def issue(cls, preview: dict) -> str:
        token = secrets.token_urlsafe(24)
        digest = hashlib.sha256(json.dumps([preview["action"], preview["symbol"], preview["plan"]],
                                           sort_keys=True).encode()).hexdigest()
        cls._store[token] = (time.time() + cls.TTL, {**preview, "digest": digest})
        return token

    @classmethod
    def redeem(cls, token: str, kind: str | None = None) -> dict:
        item = cls._store.pop(token, None)
        if not item:
            raise OrderError("Confirmation expired or already used — preview the order again")
        expires, preview = item
        if time.time() > expires:
            raise OrderError("Confirmation expired — preview the order again")
        if kind is not None and preview.get("kind") != kind:
            raise OrderError("This confirmation is for a different kind of order — preview it again")
        return preview


class OrderGuardrails:
    """Server-side checks that run before any order can be confirmed."""

    def __init__(self, settings: Settings, orders: OrderRepository, client: UpstoxClient, mode: str = ORDER_MODE_LIVE,
                 paper_cash=None):
        self.s, self.orders, self.client = settings, orders, client
        self.mode = mode                     # paper: limits count paper orders, funds = virtual cash
        self.paper_cash = paper_cash         # callable -> virtual cash (paper mode)

    @property
    def paper(self) -> bool:
        return self.mode == ORDER_MODE_PAPER

    def market_open(self) -> Check:
        try:
            st = self.client.market_status(Upstox.EXCHANGE)
            ok, detail = st == Upstox.MARKET_OPEN_STATUS, f"NSE status: {st}"
        except Exception as exc:
            n = now_ist()
            ok = n.weekday() < 5 and NSE_OPEN <= (n.hour, n.minute) < NSE_CLOSE
            detail = f"{n:%a %H:%M} IST — NSE hours are Mon–Fri 09:15–15:30 (status call failed: {exc.__class__.__name__})"
        if self.paper and not ok:           # paper trading may be tried any time (fills at the last price)
            return Check("Market open", False, False, detail + " — paper order fills at the last traded price")
        return Check("Market open", ok, True, detail)

    def daily_limit(self) -> Check:
        today = now_ist().date().isoformat()
        n = sum(1 for r in self.orders.all(mode=self.mode) if str(r.get("time", "")).startswith(today)
                and r.get("status") != OrderLogStatus.FAILED)
        return Check("Orders today", n < self.s.max_orders_per_day, True, f"{n} of {self.s.max_orders_per_day} allowed per day")

    def no_duplicate(self, symbol: str, action: str | None = None) -> Check:
        """No repeat of the same order (same stock and side) within the window — an exit right after an entry is fine."""
        cutoff = now_ist() - timedelta(minutes=self.s.duplicate_window_min)
        recent = [r for r in self.orders.all(mode=self.mode) if r.get("symbol") == symbol and r.get("status") != OrderLogStatus.FAILED
                  and (action is None or r.get("action") == action) and datetime.fromisoformat(str(r["time"])) > cutoff]
        side = f"{action.lower()} " if action else ""
        return Check("No duplicate", not recent, True,
                     f"no {side}order for {symbol} in the last {self.s.duplicate_window_min} min" if not recent
                     else f"a {side}order for {symbol} was already placed at {recent[0]['time']}")

    def price_unchanged(self, plan_price: float, ltp: float) -> Check:
        diff = abs(ltp / plan_price - 1) * 100
        return Check("Price unchanged", diff <= self.s.price_tolerance_pct, True,
                     f"plan ₹{plan_price:,.2f} vs live ₹{ltp:,.2f} ({diff:.1f}% apart, limit {self.s.price_tolerance_pct}%)")

    def funds(self, value: float) -> Check:
        if self.paper:
            cash = float(self.paper_cash() if self.paper_cash else 0)
            return Check("Funds available", value <= cash, True, f"order ₹{value:,.2f} vs ₹{cash:,.2f} virtual paper cash")
        try:
            from .broker import Broker

            avail = Broker(self.s).overview().get("available_margin") or 0.0
            return Check("Funds available", value <= avail, True,
                         f"order ₹{value:,.2f} vs available ₹{avail:,.2f} in your Upstox account")
        except Exception as exc:
            return Check("Funds available", False, True, f"couldn't read funds: {exc.__class__.__name__}")

    def buy_checks(self, symbol: str, qty: int, price: float, value: float, stop: float, target: float,
                   tool_active: list[dict], held_qty: dict[str, int]) -> list[Check]:
        mine = next((p for p in tool_active if p["symbol"] == symbol), None)
        outside = held_qty.get(symbol, 0) - (int(mine["qty"]) if mine and mine["status"] != ToolStatus.PENDING else 0)
        checks = [
            Check("Quantity", qty >= 1, True, f"{qty} shares"),
            Check("Order value cap", value <= self.s.max_order_value, True,
                  f"₹{value:,.2f} vs cap ₹{self.s.max_order_value:,.0f} (config.yaml max_order_value)"),
            Check("Stop below price", stop < price, True, f"stop ₹{stop:,.2f} < price ₹{price:,.2f}"),
            Check("Target above price", target > price, True, f"target ₹{target:,.2f} > price ₹{price:,.2f}"),
            Check("Tool portfolio size", len(tool_active) < self.s.max_open_positions, True,
                  f"{len(tool_active)} of {self.s.max_open_positions} tool positions open (holdings bought outside the tool don't count)"),
            Check("Not already in tool portfolio", mine is None, True,
                  f"the tool already has a {mine['status'].lower()} {symbol} position of {mine['qty']}" if mine
                  else f"no open {symbol} position from this tool"),
            self.funds(value),
        ]
        if outside > 0:
            checks.append(Check("Also held outside the tool", True, False,
                                f"you hold {outside} {symbol} bought directly in Upstox — the tool tracks its "
                                f"{qty} separately and will only ever sell its own shares"))
        return checks

    def common(self, symbol: str, action: str | None = None) -> list[Check]:
        return [self.daily_limit(), self.no_duplicate(symbol, action), self.market_open()]


class UpstoxOrderExecutor:
    """Sends confirmed orders to Upstox."""

    TAG = Upstox.ORDER_TAG

    def __init__(self, client: UpstoxClient):
        self.client = client

    def buy_with_gtt(self, plan: dict) -> dict:
        sdk, api = self.client.connect()
        body = sdk.GttPlaceOrderRequest(
            type=Upstox.GTT_TYPE_MULTIPLE, quantity=plan["qty"], product=Upstox.PRODUCT_DELIVERY,
            instrument_token=plan["instrument_key"], transaction_type=Side.BUY, rules=[
                sdk.GttRule(strategy=GttLeg.ENTRY, trigger_type=Upstox.TRIGGER_IMMEDIATE, trigger_price=plan["price"]),
                sdk.GttRule(strategy=GttLeg.TARGET, trigger_type=Upstox.TRIGGER_IMMEDIATE, trigger_price=plan["target"]),
                # trailing_gap: Upstox moves the stop up as the price rises, keeping this gap (trailing stop-loss)
                sdk.GttRule(strategy=GttLeg.STOPLOSS, trigger_type=Upstox.TRIGGER_IMMEDIATE, trigger_price=plan["stop_loss"],
                            trailing_gap=plan.get("trailing_gap") or None),
            ])
        resp = sdk.OrderApiV3(api).place_gtt_order(body)
        ids = (resp.data.gtt_order_ids if resp and resp.data else None) or []
        return {"status": OrderLogStatus.GTT_PLACED, "gtt_id": ",".join(ids), "message": "buy + SL + target GTT placed"}

    def sell_and_clear(self, plan: dict) -> dict:
        sdk, api = self.client.connect()
        orders = sdk.OrderApiV3(api)
        msgs = []
        if plan.get("gtt_id"):
            for gid in str(plan["gtt_id"]).split(","):
                orders.cancel_gtt_order(sdk.GttCancelOrderRequest(gtt_order_id=gid))
            msgs.append(f"cancelled GTT {plan['gtt_id']}")
        body = sdk.PlaceOrderV3Request(
            quantity=plan["qty"], product=Upstox.PRODUCT_DELIVERY, validity=Upstox.VALIDITY_DAY, price=0.0, tag=self.TAG,
            instrument_token=plan["instrument_key"], order_type=Upstox.ORDER_TYPE_MARKET, transaction_type=Side.SELL,
            disclosed_quantity=0, trigger_price=0.0, is_amo=False, slice=True)
        resp = orders.place_order(body)
        ids = (resp.data.order_ids if resp and resp.data else None) or []
        msgs.append("market sell placed")
        return {"status": OrderLogStatus.SELL_PLACED, "order_id": ",".join(ids), "gtt_id": plan.get("gtt_id"),
                "message": "; ".join(msgs)}


class OrderService:
    """Preview -> confirm -> place, plus the order log and current positions."""

    # Your own limits, not technical problems: on a manual order (you confirm it yourself) a failed one is a
    # warning and the order may still be placed. The autopilots keep them as hard stops.
    SOFT_ON_MANUAL = frozenset({"Order value cap", "Orders today", "No duplicate", "Price unchanged", "Tool portfolio size"})

    def __init__(self, settings: Settings):
        from .paper import PaperAccount, PaperExecutor, TradingMode

        self.s = settings
        self.repos = Repositories.for_schema(settings.db_schema)
        self.client = UpstoxClient(settings)
        self.universe = Universe(settings, self.repos)
        self.mode = TradingMode.get(self.repos)
        self.paper = self.mode == ORDER_MODE_PAPER
        self.guardrails = OrderGuardrails(settings, self.repos.orders, self.client, self.mode,
                                          paper_cash=PaperAccount(self.repos).cash)
        # paper mode never gets an Upstox executor: no code path below can send a real order
        self.executor = PaperExecutor() if self.paper else UpstoxOrderExecutor(self.client)
        self.tool = ToolPortfolio.for_repos(self.repos, self.mode)

    # ------------------------------------------------------------ log & positions
    def orders(self) -> list[dict]:
        return self.repos.orders.all()

    def _record(self, row: dict) -> int:
        return self.repos.orders.add({"time": now_ist().isoformat(timespec="seconds"), "mode": self.mode, **row})

    def held_qty(self) -> dict[str, int]:
        if self.paper:   # paper positions hold virtual shares only
            return self.tool.owned_qty()
        from .broker import Broker

        return Broker(self.s).held_qty()

    # ------------------------------------------------------------ preview
    def preview(self, action: str, symbol: str, qty: int | None = None, price: float | None = None,
                stop_loss: float | None = None, target: float | None = None, manual: bool = False,
                trail_pct: float | None = None) -> dict:
        action, symbol = action.upper(), symbol.upper()
        if action not in (Side.BUY, Side.SELL):
            raise OrderError("action must be BUY or SELL")
        stock = self.universe.get(symbol)
        checks = [Check("NIFTY 100 stock", stock is not None, True, f"{symbol} is{'' if stock else ' not'} in NIFTY 100")]
        if not stock:
            return self._finish(action, symbol, {}, checks)
        checks.append(Check("Upstox connected", self.s.has_upstox_token, not self.paper,
                            "logged in" if self.s.has_upstox_token else
                            ("not connected — the paper fill uses the planned price" if self.paper else "log in to Upstox first")))
        ltp = self._ltp(stock)
        if ltp is None:
            checks.append(Check("Live price", False, not self.paper, "couldn't fetch the live price from Upstox"
                                + (" — using the planned price" if self.paper else "")))
        elif price:
            checks.append(self.guardrails.price_unchanged(price, ltp))
        live_price = ltp or price
        if not live_price:
            raise OrderError("No price available — connect Upstox")

        held = self.held_qty()
        if action == Side.BUY:
            plan, more = self._buy_plan(stock, int(qty or 0), live_price, stop_loss, target, held, trail_pct)
        else:
            plan, more = self._sell_plan(stock, qty, live_price, held)
        checks += more + self.guardrails.common(symbol, action)
        if manual:
            checks = [Check(c.name, c.ok, False, f"{c.detail} — warning only, you can still place it")
                      if c.name in self.SOFT_ON_MANUAL and c.blocking and not c.ok else c for c in checks]
        return self._finish(action, symbol, plan, checks)

    def _ltp(self, stock: Stock) -> float | None:
        if not self.s.has_upstox_token:
            return None
        try:
            return self.client.ltp([stock.upstox_key]).get(stock.upstox_key)
        except Exception as exc:
            log.info("[ORDERS] LTP failed: %s", exc)
            return None

    def _buy_plan(self, stock: Stock, qty: int, price: float, stop_loss, target, held: dict[str, int], trail_pct=None):
        tick = equity_tick(price)        # every GTT trigger must be a multiple of the stock's tick size
        price = to_tick(price, tick)
        value = round(qty * price, 2)
        stop_loss = to_tick(float(stop_loss) if stop_loss else price * (1 - self.s.stop_loss_pct / 100), tick)
        target = to_tick(float(target) if target else price * (1 + self.s.target_pct / 100), tick)
        checks = self.guardrails.buy_checks(stock.symbol, qty, price, value, stop_loss, target, self.tool.active(), held)
        gap, check = self._trailing_gap(price, stop_loss, tick, trail_pct)
        if check:
            checks.append(check)
        plan = {"qty": qty, "price": round(price, 2), "stop_loss": stop_loss, "target": target, "value": value,
                "trailing_gap": gap, "trail_pct": round(gap / price * 100, 2) if gap else 0,
                "max_loss": round(qty * (stop_loss - price), 2), "potential_gain": round(qty * (target - price), 2),
                "instrument_key": stock.upstox_key, "name": stock.name}
        return plan, checks

    def _trailing_gap(self, price: float, stop: float, tick: float, trail_pct) -> tuple[float, Check | None]:
        """Trailing stop-loss gap in rupees. None = the stop's own distance (the stop trails at the distance it starts at);
        0 = no trailing. Upstox needs the gap to be at least 10% of (price - stop) and, like every price, on the tick."""
        if trail_pct is not None and float(trail_pct) <= 0:
            return 0.0, Check("Trailing stop-loss", True, False, "off — the stop stays where it is")
        dist = price - stop
        if dist <= 0:
            return 0.0, None
        gap = dist if trail_pct is None else price * float(trail_pct) / 100
        gap = max(tick, to_tick(gap, tick))
        ok = gap >= 0.1 * dist - 1e-9 and gap < price
        return gap, Check("Trailing stop-loss", ok, True,
                          f"stop follows the price up, ₹{gap:,.2f} ({gap / price * 100:.1f}%) below the highest price since the buy"
                          if ok else f"gap ₹{gap:,.2f} must be at least ₹{0.1 * dist:,.2f} (10% of price − stop, Upstox rule)")

    def _sell_plan(self, stock: Stock, qty, price: float, held: dict[str, int]):
        """Sells only the tool's own shares of this stock — never shares bought directly in Upstox."""
        pos = self.tool.active_for(stock.symbol)
        tool_qty = int(pos["qty"]) if pos and pos["status"] == ToolStatus.OPEN else 0
        in_demat = held.get(stock.symbol, 0)
        qty = int(qty or tool_qty)
        checks = [
            Check("Tool position open", tool_qty > 0, True,
                  f"tool owns {tool_qty} {stock.symbol}" if tool_qty else
                  (f"tool position is {pos['status'].lower()}" if pos else
                   f"no {stock.symbol} position from this tool — sell shares bought elsewhere in Upstox")),
            Check("Quantity", 1 <= qty <= tool_qty, True, f"sell {qty} of the tool's {tool_qty}"),
            Check("Shares in demat", in_demat >= qty, True, f"{in_demat} {stock.symbol} in your demat"),
        ]
        if in_demat > tool_qty:
            checks.append(Check("Your other shares untouched", True, False,
                                f"{in_demat - tool_qty} {stock.symbol} bought outside the tool stay as they are"))
        plan = {"qty": qty, "price": round(price, 2), "value": round(qty * price, 2),
                "gtt_id": pos.get("gtt_id") if pos else None, "position_id": pos.get("id") if pos else None,
                "avg_price": (pos.get("fill_price") or pos.get("plan_price")) if pos else None,
                "instrument_key": stock.upstox_key, "name": stock.name}
        if plan["avg_price"]:
            plan["pnl_estimate"] = round(qty * (price - float(plan["avg_price"])), 2)
        return plan, checks

    def _finish(self, action: str, symbol: str, plan: dict, checks: list[Check]) -> dict:
        out = [c.to_dict() for c in checks]
        blocked = [c["check"] for c in out if c["blocking"] and not c["ok"]]
        steps = self._steps(action, plan)
        if self.paper and plan:
            steps = [f"PAPER order — filled at once at ~₹{plan['price']:,.2f} with virtual money; nothing is sent to Upstox",
                     *([f"Stop-loss ₹{plan['stop_loss']:,.2f} and target ₹{plan['target']:,.2f} are watched against the live price"]
                       if action == Side.BUY else [])]
        preview = {"mode": self.mode, "action": action, "symbol": symbol, "plan": plan, "checks": out,
                   "blocked_by": blocked, "steps": steps}
        if not blocked:
            preview.update(confirm_token=ConfirmationTokens.issue(preview), expires_in=ConfirmationTokens.TTL)
        return preview

    @staticmethod
    def _steps(action: str, plan: dict) -> list[str]:
        if not plan:
            return []
        if action == Side.BUY:
            return [f"Upstox GTT (MULTIPLE, delivery): ENTRY buy {plan['qty']} now at market (~₹{plan['price']:,.2f})",
                    f"STOPLOSS leg: sell all if price falls to ₹{plan['stop_loss']:,.2f}"
                    + (f", trailing — it moves up with the price, staying ₹{plan['trailing_gap']:,.2f} below the highest price"
                       if plan.get("trailing_gap") else ""),
                    f"TARGET leg: sell all if price reaches ₹{plan['target']:,.2f}",
                    "Whichever exit triggers first cancels the other"]
        return [f"Cancel the tool's GTT {plan.get('gtt_id') or '(none found)'}",
                f"Market SELL {plan['qty']} (delivery) at ~₹{plan['price']:,.2f} — only the tool's shares"]

    # ------------------------------------------------------------ place
    def _place_paper(self, action: str, symbol: str, plan: dict) -> dict:
        """Paper order: filled at once at the planned (live) price — never touches Upstox."""
        fill = self.executor.fill(action, plan["qty"], plan["price"])
        row = {"action": action, "symbol": symbol, "qty": plan["qty"], "price": plan["price"], "stop_loss": plan.get("stop_loss"),
               "target": plan.get("target"), "value": plan["value"], "status": OrderLogStatus.PAPER_FILLED,
               "order_id": fill["order_id"], "message": fill["message"], "broker_status": "paper: filled"}
        order_row = self._record(row)
        now = now_ist().isoformat(timespec="seconds")
        if action == Side.BUY:
            pid = self.tool.opened(symbol=symbol, qty=plan["qty"], price=plan["price"], stop_loss=plan["stop_loss"],
                                   target=plan["target"], gtt_id=None, buy_order_row=order_row, trail_gap=plan.get("trailing_gap"))
            self.repos.tool_positions.update(pid, status=ToolStatus.OPEN, fill_price=fill["avg_price"], entry_order_id=fill["order_id"],
                                             opened_at=now, updated_at=now, note="paper: bought — stop-loss and target watched")
            row["tool_position_id"] = pid
        elif plan.get("position_id"):
            entry = float(plan.get("avg_price") or plan["price"])
            self.repos.tool_positions.update(plan["position_id"], status=ToolStatus.CLOSED, exit_price=fill["avg_price"],
                                             exit_reason=ExitReason.SOLD_FROM_TOOL, exit_order_id=fill["order_id"],
                                             sell_order_row=order_row, closed_at=now, updated_at=now, note="paper: sold",
                                             pnl=round((fill["avg_price"] - entry) * plan["qty"], 2))
        return {**row, "mode": self.mode}

    def place(self, token: str) -> dict:
        pv = ConfirmationTokens.redeem(token)
        if pv.get("kind"):
            raise OrderError("This confirmation is for a different kind of order — preview it again")
        if pv.get("mode", ORDER_MODE_LIVE) != self.mode:
            raise OrderError(f"The app switched to {self.mode} trading after this preview — preview the order again")
        action, symbol, plan = pv["action"], pv["symbol"], pv["plan"]
        if self.paper:
            return self._place_paper(action, symbol, plan)
        row = {"action": action, "symbol": symbol, "qty": plan["qty"], "price": plan["price"],
               "stop_loss": plan.get("stop_loss"), "target": plan.get("target"), "value": plan["value"]}
        try:
            row.update(self.executor.buy_with_gtt(plan) if action == Side.BUY else self.executor.sell_and_clear(plan))
        except Exception as exc:
            body = getattr(exc, "body", None)
            row.update(status=OrderLogStatus.FAILED, message=f"{exc.__class__.__name__}: {body or exc}"[:Limits.ORDER_MESSAGE_MAX])
            self._record(row)
            raise OrderError(f"Upstox rejected the order: {row['message']}") from exc
        order_row = self._record(row)
        if action == Side.BUY:
            row["tool_position_id"] = self.tool.opened(
                symbol=symbol, qty=plan["qty"], price=plan["price"], stop_loss=plan["stop_loss"], target=plan["target"],
                gtt_id=row.get("gtt_id"), buy_order_row=order_row, trail_gap=plan.get("trailing_gap"))
        elif plan.get("position_id"):
            self.tool.selling(plan["position_id"], order_id=row.get("order_id"), sell_order_row=order_row)
        return {**row, "mode": self.mode}
