"""
Options for the 9/21 EMA system — real Upstox orders, never automatic.

  Bullish crossover -> BUY a call (CE)      Bearish crossover -> BUY a put (PE)
  Exit              -> SELL the same contract (on the opposite crossover, or whenever you choose)

Same safety flow as the 52-week orders (screener/orders.py):
  preview_buy / preview_exit -> plan + guardrail checks + a one-time confirm token (none if a check blocks)
  the UI shows everything in a confirmation popup -> place(token) sends exactly that order

Orders are LIMIT orders (option prices jump; a market order can fill far away): buys at the live price
plus a small buffer, exits at the live price minus a buffer. Positions are tracked in option_positions,
apart from the 52-week tool portfolio.
"""
from __future__ import annotations

import logging
import math
import time
from datetime import date, datetime
from threading import Lock

from .constants import IST, LOGGER_NAME, ORDER_MODE_LIVE, ORDER_MODE_PAPER, Limits, OrderLogStatus, Side, Upstox
from .orders import Check, ConfirmationTokens, OrderError, OrderGuardrails, now_ist
from .repositories import Repositories
from .settings import Settings
from .upstox import UpstoxClient

log = logging.getLogger(LOGGER_NAME)

KIND_BUY = "ema_option_buy"
KIND_EXIT = "ema_option_exit"
KIND_EQ_BUY = "ema_equity_buy"     # intraday shares bought by hand from the EMA signal of a stock


class OptStatus:
    PENDING = "PENDING"       # limit buy sent, not filled yet
    OPEN = "OPEN"             # bought
    EXITING = "EXITING"       # sell sent
    CLOSED = "CLOSED"
    CANCELLED = "CANCELLED"   # buy never filled / cancelled
    FAILED = "FAILED"         # rejected by Upstox


ACTIVE = (OptStatus.PENDING, OptStatus.OPEN, OptStatus.EXITING)


def tick_round(price: float, tick: float, up: bool) -> float:
    tick = tick or 0.05
    n = price / tick
    n = math.ceil(n - 1e-9) if up else math.floor(n + 1e-9)
    return round(max(tick, n * tick), 2)


def estimate_charges(buy_value: float, sell_value: float) -> float:
    """NSE index-option charges for one round trip (approximate, flat-fee broker)."""
    brokerage = 40.0                                     # ₹20 per executed order x 2
    stt = 0.001 * sell_value                             # 0.1% of the sell premium
    exchange = 0.0003503 * (buy_value + sell_value)      # NSE transaction charge
    sebi = 0.000001 * (buy_value + sell_value)
    gst = 0.18 * (brokerage + exchange + sebi)
    stamp = 0.00003 * buy_value
    return round(brokerage + stt + exchange + sebi + gst + stamp, 2)


class OptionChain:
    """Option contracts of an underlying (cached 30 minutes; the list changes once a day)."""

    _cache: dict[str, tuple[float, list[dict]]] = {}
    _lock = Lock()

    def __init__(self, client: UpstoxClient):
        self.client = client

    def contracts(self, underlying_key: str) -> list[dict]:
        with self._lock:
            hit = self._cache.get(underlying_key)
            if hit and time.time() - hit[0] < 1800:
                return hit[1]
        sdk, api = self.client.connect()
        rows = sdk.OptionsApi(api).get_option_contracts(underlying_key).data or []
        out = []
        for r in rows:
            if r.instrument_type not in ("CE", "PE") or not r.expiry:
                continue
            exp = r.expiry.astimezone(IST).date() if isinstance(r.expiry, datetime) else date.fromisoformat(str(r.expiry)[:10])
            out.append({"instrument_key": r.instrument_key, "trading_symbol": r.trading_symbol, "option_type": r.instrument_type,
                        "strike": float(r.strike_price), "expiry": exp.isoformat(), "lot_size": int(r.lot_size or 1),
                        "tick_size": float(r.tick_size or 0.05) / (100 if (r.tick_size or 0) >= 1 else 1)})
        with self._lock:
            self._cache[underlying_key] = (time.time(), out)
        return out

    @staticmethod
    def pick(contracts: list[dict], spot: float, option_type: str, expiry: str = "nearest", offset: int = 0) -> dict:
        """ATM contract (offset > 0 = that many strikes out of the money) of the nearest / next expiry."""
        today = now_ist().date().isoformat()
        expiries = sorted({c["expiry"] for c in contracts if c["expiry"] >= today})
        if not expiries:
            raise OrderError("No option contracts found for this instrument")
        exp = expiries[min(1, len(expiries) - 1)] if expiry == "next" else expiries[0]
        same = sorted((c for c in contracts if c["expiry"] == exp and c["option_type"] == option_type), key=lambda c: c["strike"])
        if not same:
            raise OrderError(f"No {option_type} contracts for {exp}")
        atm = min(range(len(same)), key=lambda i: abs(same[i]["strike"] - spot))
        step = offset if option_type == "CE" else -offset            # OTM: higher strike for calls, lower for puts
        return {**same[max(0, min(len(same) - 1, atm + step))], "atm_strike": same[atm]["strike"],
                "expiries": expiries[:4]}


class OptionOrderService:
    """Preview -> confirm -> place for EMA option buys and exits, and the option positions."""

    def __init__(self, settings: Settings):
        self.s = settings
        self.repos = Repositories.for_schema(settings.db_schema)
        self.client = UpstoxClient(settings)
        self.chain = OptionChain(self.client)
        from .paper import PaperAccount, PaperExecutor, TradingMode

        self.mode = TradingMode.get(self.repos)
        self.paper = self.mode == ORDER_MODE_PAPER
        self.paper_executor = PaperExecutor() if self.paper else None
        self.guard = OrderGuardrails(settings, self.repos.orders, self.client, self.mode,
                                     paper_cash=PaperAccount(self.repos).cash)

    # ---------------------------------------------------------------- positions
    def positions(self, sync: bool = True) -> list[dict]:
        if sync:
            try:
                self.sync()
            except Exception as exc:   # not connected: show what we know
                log.info("[OPTIONS] sync skipped: %s", exc)
        rows = self.repos.options.all(self.mode)
        live = [p for p in rows if p["status"] in (OptStatus.OPEN, OptStatus.EXITING)]
        ltp = {}
        if live and self.s.has_upstox_token:
            try:
                ltp = self.client.ltp([p["instrument_key"] for p in live])
            except Exception as exc:
                log.info("[OPTIONS] LTP failed: %s", exc)
        for p in rows:
            p["ltp"] = ltp.get(p["instrument_key"])
            if p["status"] in (OptStatus.OPEN, OptStatus.EXITING) and p["ltp"] and p["entry_price"]:
                p["unrealised_pnl"] = round((p["ltp"] - p["entry_price"]) * p["qty"], 2)
            p["invested"] = round((p["entry_price"] or p["limit_price"] or 0) * p["qty"], 2)
        return rows

    def active(self) -> list[dict]:
        """Option positions bought by hand (the autopilot's own positions are managed by the autopilot)."""
        return [p for p in self.repos.options.all(self.mode) if p["status"] in ACTIVE and not p.get("plan_id")]

    def sync(self) -> int:
        """Read fills from Upstox: pending buys -> open / failed, exits -> closed, square-offs done outside the app."""
        if self.paper:          # paper positions fill at once; there is nothing at Upstox to sync
            return 0
        from .broker import Broker

        todo = self.active()
        if not todo:
            return 0
        now = now_ist().isoformat(timespec="seconds")
        changed = 0
        today = now_ist().date().isoformat()
        for p in list(todo):        # an expired contract is gone whatever Upstox says (and needs no Upstox login to know)
            if p["status"] == OptStatus.OPEN and p.get("expiry") and str(p["expiry"])[:10] < today:
                self.repos.options.update(p["id"], status=OptStatus.CLOSED, closed_at=now, updated_at=now,
                                          note="Contract expired — exit price unknown, check Upstox Reports")
                todo.remove(p)
                changed += 1
        if not todo:
            return changed
        broker = Broker(self.s)
        positions = None
        for p in todo:
            if p["status"] == OptStatus.PENDING and p["entry_order_id"]:
                st = broker.order_status(p["entry_order_id"])
                s = (st or {}).get("status", "").lower()
                if s == Upstox.ORDER_COMPLETE:
                    self.repos.options.update(p["id"], status=OptStatus.OPEN, entry_price=st["avg_price"], opened_at=now, updated_at=now)
                elif s == Upstox.ORDER_REJECTED:
                    self.repos.options.update(p["id"], status=OptStatus.FAILED, note=st.get("message") or "rejected", updated_at=now)
                elif s == Upstox.ORDER_CANCELLED:
                    self.repos.options.update(p["id"], status=OptStatus.CANCELLED, note="buy cancelled", updated_at=now)
                else:
                    continue
                changed += 1
            elif p["status"] == OptStatus.EXITING and p["exit_order_id"]:
                st = broker.order_status(p["exit_order_id"])
                s = (st or {}).get("status", "").lower()
                if s == Upstox.ORDER_COMPLETE:
                    self._close(p, float(st["avg_price"]), "Sold from the app", now)
                elif s in (Upstox.ORDER_REJECTED, Upstox.ORDER_CANCELLED):   # exit failed: still holding
                    self.repos.options.update(p["id"], status=OptStatus.OPEN, note=f"exit {s}: {st.get('message') or ''}", updated_at=now)
                else:
                    continue
                changed += 1
            elif p["status"] == OptStatus.OPEN:
                positions = positions if positions is not None else broker.positions()
                mine = next((x for x in positions if x["symbol"] == (p["trading_symbol"] or "").upper()), None)
                if mine and int(mine["qty"] or 0) == 0 and (mine["sell_qty"] or 0) >= p["qty"]:
                    sells = [t for t in broker.trades() if t["symbol"] == mine["symbol"] and t["side"] == Side.SELL]
                    qty = sum(t["qty"] for t in sells) or 0
                    price = (sum(t["qty"] * t["price"] for t in sells) / qty) if qty else (mine.get("last_price") or 0)
                    self._close(p, float(price), "Closed outside the app (or Upstox auto square-off)", now)
                    changed += 1
                elif mine is None and self._gone_from_broker(p):
                    # not in Upstox any more: an intraday buy from an earlier day was squared off, or the contract expired
                    self.repos.options.update(p["id"], status=OptStatus.CLOSED, closed_at=now, updated_at=now,
                                              note="No longer in Upstox (expired or squared off) — exit price unknown, check Upstox Reports")
                    changed += 1
        return changed

    @staticmethod
    def _gone_from_broker(p: dict) -> bool:
        """An OPEN position Upstox no longer lists can't still be open: its contract expired, or it was an intraday
        buy from an earlier day (Upstox squares those off). Carry-forward (NRML) positions that haven't expired are kept."""
        today = now_ist().date().isoformat()
        if p.get("expiry") and str(p["expiry"])[:10] < today:
            return True
        opened = str(p.get("opened_at") or p.get("created_at") or "")[:10]
        return p.get("product") == Upstox.PRODUCT_INTRADAY and bool(opened) and opened < today

    def _close(self, p: dict, exit_price: float, reason: str, now: str) -> None:
        from .autopilot import charges_for

        entry = float(p["entry_price"] or p["limit_price"] or 0)
        charges = charges_for(p.get("segment") or "option", entry * p["qty"], exit_price * p["qty"])
        self.repos.options.update(p["id"], status=OptStatus.CLOSED, exit_price=exit_price, closed_at=now, updated_at=now,
                                  pnl=round((exit_price - entry) * p["qty"], 2), charges=charges, note=reason)

    # ---------------------------------------------------------------- previews
    def preview_buy(self, signal: dict, lots: int = 1, expiry: str = "nearest", offset: int = 0,
                    product: str = Upstox.PRODUCT_INTRADAY, option_type: str | None = None, buffer_pct: float = 1.0) -> dict:
        lots, offset = int(lots or 1), max(0, int(offset or 0))
        product = product if product in (Upstox.PRODUCT_INTRADAY, Upstox.PRODUCT_DELIVERY) else Upstox.PRODUCT_INTRADAY
        trend_type = "CE" if signal["trend"] == "bullish" else "PE"
        option_type = (option_type or trend_type).upper()
        if option_type not in ("CE", "PE"):
            raise OrderError("option type must be CE or PE")
        contract = self.chain.pick(self.chain.contracts(signal["instrument_key"]), signal["last_price"], option_type, expiry, offset)
        ltp = self.client.ltp([contract["instrument_key"]]).get(contract["instrument_key"])
        qty = lots * contract["lot_size"]
        limit = tick_round(ltp * (1 + buffer_pct / 100), contract["tick_size"], up=True) if ltp else None
        value = round((limit or 0) * qty, 2)
        active = [p for p in self.active() if (p.get("segment") or "option") == "option"]
        cross = signal.get("last_cross") or {}
        checks = [
            Check("Live option price", bool(ltp), True, f"{contract['trading_symbol']} last traded at ₹{ltp:,.2f}" if ltp
                  else "Upstox returned no price for this contract"),
            Check("Follows the signal", option_type == trend_type, False,
                  f"trend is {signal['trend']} → {trend_type}" + ("" if option_type == trend_type else f", but you picked {option_type}")),
            Check("Fresh crossover", bool(signal.get("fresh_cross")), False,
                  "the crossover happened on the last closed candle" if signal.get("fresh_cross") else
                  f"the last crossover was {cross.get('bars_ago', '?')} candles ago ({cross.get('time', '—')}) — late entry"),
            Check("Lots", 1 <= lots <= self.s.max_option_lots, True,
                  f"{lots} lot(s) × {contract['lot_size']} = {qty} units (max {self.s.max_option_lots} lots)"),
            Check("Premium cap", value <= self.s.max_option_order_value, True,
                  f"₹{value:,.2f} vs cap ₹{self.s.max_option_order_value:,.0f} (config.yaml max_option_order_value)"),
            Check("One EMA position at a time", not active, True,
                  "no open EMA option position" if not active else
                  f"{active[0]['trading_symbol']} is still {active[0]['status'].lower()} — exit it first"),
            self.guard.funds(value),
            *self.guard.common(contract["trading_symbol"], Side.BUY),
        ]
        if contract["expiry"] == now_ist().date().isoformat():
            checks.append(Check("Expiry day", True, False, "this contract expires today — its value can fall to zero by 3:30 PM"))
        plan = {
            "underlying": signal["symbol"], "underlying_key": signal["instrument_key"], "spot": signal["last_price"],
            "instrument_key": contract["instrument_key"], "trading_symbol": contract["trading_symbol"],
            "option_type": option_type, "strike": contract["strike"], "atm_strike": contract["atm_strike"],
            "expiry": contract["expiry"], "lot_size": contract["lot_size"], "lots": lots, "qty": qty, "ltp": ltp,
            "price": limit, "value": value, "max_loss": value, "product": product, "buffer_pct": buffer_pct,
            "signal": signal["trend"], "signal_time": cross.get("time"), "timeframe": signal.get("timeframe"),
        }
        steps = [f"LIMIT BUY {qty} {contract['trading_symbol']} ({lots} lot × {contract['lot_size']}) at up to ₹{limit:,.2f}"
                 if limit else "—",
                 f"Product: {'Intraday — Upstox squares it off before the close' if product == Upstox.PRODUCT_INTRADAY else 'Carry forward (NRML) — held until you exit or expiry'}",
                 f"Most you can lose: the whole premium, ₹{value:,.2f}",
                 "Exit from the EMA page when the signal turns (opposite crossover) — the app never sells on its own"]
        return self._finish(KIND_BUY, Side.BUY, contract["trading_symbol"], plan, checks, steps)

    def preview_equity_buy(self, signal: dict, qty: int, buffer_pct: float = 0.3) -> dict:
        """Intraday (product I) limit buy of a stock's shares from its EMA signal. Sold from the EMA page or at 3:15 PM by Upstox."""
        key, symbol = signal["instrument_key"], str(signal["symbol"]).upper()
        if str(key).startswith("NSE_INDEX"):
            raise OrderError("An index can't be bought as shares — trade it with options")
        qty = int(qty or 0)
        ltp = self.client.ltp([key]).get(key)
        limit = tick_round(ltp * (1 + buffer_pct / 100), 0.05, up=True) if ltp else None
        value = round((limit or 0) * qty, 2)
        mine = [p for p in self.active() if p["instrument_key"] == key]
        cross = signal.get("last_cross") or {}
        cap = self.s.autopilot_max_budget
        checks = [
            Check("Live price", bool(ltp), True, f"{symbol} last traded at ₹{ltp:,.2f}" if ltp else "Upstox returned no price"),
            Check("Follows the signal", signal["trend"] == "bullish", False,
                  "trend is bullish" if signal["trend"] == "bullish" else "trend is bearish — buying against the signal"),
            Check("Fresh crossover", bool(signal.get("fresh_cross")), False,
                  "the crossover happened on the last closed candle" if signal.get("fresh_cross") else
                  f"the last crossover was {cross.get('bars_ago', '?')} candles ago — late entry"),
            Check("Quantity", qty >= 1, True, f"{qty} shares"),
            Check("Order value cap", value <= cap, True, f"₹{value:,.2f} vs cap ₹{cap:,.0f} (config.yaml autopilot_max_budget)"),
            Check("Not already holding", not mine, True,
                  f"no open EMA position in {symbol}" if not mine else f"{symbol} is already {mine[0]['status'].lower()} — exit it first"),
            self.guard.funds(value),
            *self.guard.common(symbol, Side.BUY),
        ]
        plan = {"underlying": symbol, "underlying_key": key, "spot": ltp, "instrument_key": key, "trading_symbol": symbol,
                "option_type": None, "strike": None, "atm_strike": None, "expiry": None, "lot_size": 1, "lots": None, "qty": qty,
                "ltp": ltp, "price": limit, "value": value, "max_loss": value, "product": Upstox.PRODUCT_INTRADAY,
                "buffer_pct": buffer_pct, "signal": signal["trend"], "signal_time": cross.get("time"),
                "timeframe": signal.get("timeframe"), "segment": "equity"}
        steps = [f"LIMIT BUY {qty} {symbol} shares at up to ₹{limit:,.2f} (intraday)" if limit else "—",
                 "Intraday: sell it from the EMA page when the signal turns — Upstox squares off anything left near 3:15 PM",
                 f"Money needed: about ₹{value:,.2f}"]
        return self._finish(KIND_EQ_BUY, Side.BUY, symbol, plan, checks, steps)

    def preview_exit(self, position_id: int, buffer_pct: float = 1.0) -> dict:
        p = self.repos.options.get(int(position_id))
        if not p:
            raise OrderError("Position not found")
        ltp = self.client.ltp([p["instrument_key"]]).get(p["instrument_key"]) if self.s.has_upstox_token else None
        tick = 0.05
        limit = tick_round(ltp * (1 - buffer_pct / 100), tick, up=False) if ltp else None
        entry = float(p["entry_price"] or p["limit_price"] or 0)
        checks = [
            Check("Position open", p["status"] == OptStatus.OPEN, True, f"{p['trading_symbol']} is {p['status'].lower()}"),
            Check("Live option price", bool(ltp), True, f"last traded at ₹{ltp:,.2f}" if ltp else "no live price from Upstox"),
            self.guard.market_open(),
        ]
        pnl = round(((limit or 0) - entry) * p["qty"], 2) if limit else None
        plan = {"position_id": p["id"], "instrument_key": p["instrument_key"], "trading_symbol": p["trading_symbol"],
                "qty": p["qty"], "lots": p["lots"], "lot_size": p["lot_size"], "ltp": ltp, "price": limit,
                "value": round((limit or 0) * p["qty"], 2), "entry_price": entry, "pnl_estimate": pnl,
                "product": p["product"], "option_type": p["option_type"], "strike": p["strike"], "expiry": p["expiry"],
                "segment": p.get("segment") or "option"}
        steps = [f"LIMIT SELL {p['qty']} {p['trading_symbol']} at no less than ₹{limit:,.2f}" if limit else "—",
                 f"Bought at ₹{entry:,.2f} → about ₹{pnl:,.2f} before charges" if pnl is not None else ""]
        return self._finish(KIND_EXIT, Side.SELL, p["trading_symbol"], plan, checks, [x for x in steps if x])

    def _finish(self, kind, action, symbol, plan, checks, steps) -> dict:
        out = [c.to_dict() for c in checks]
        blocked = [c["check"] for c in out if c["blocking"] and not c["ok"]]
        if self.paper and plan.get("price"):
            steps = [f"PAPER order — filled at once at the live price ₹{plan.get('ltp') or plan['price']:,.2f} with virtual money; "
                     "nothing is sent to Upstox", *steps[1:]]
        preview = {"mode": self.mode, "kind": kind, "action": action, "symbol": symbol, "plan": plan, "checks": out,
                   "blocked_by": blocked, "steps": steps}
        if not blocked:
            preview.update(confirm_token=ConfirmationTokens.issue(preview), expires_in=ConfirmationTokens.TTL)
        return preview

    # ---------------------------------------------------------------- place
    def _send(self, plan: dict, side: str) -> str:
        sdk, api = self.client.connect()
        body = sdk.PlaceOrderV3Request(
            quantity=plan["qty"], product=plan["product"], validity=Upstox.VALIDITY_DAY, price=plan["price"],
            tag=Upstox.OPTION_ORDER_TAG, instrument_token=plan["instrument_key"], order_type=Upstox.ORDER_TYPE_LIMIT,
            transaction_type=side, disclosed_quantity=0, trigger_price=0.0, is_amo=False, slice=True)
        resp = sdk.OrderApiV3(api).place_order(body)
        return ",".join((resp.data.order_ids if resp and resp.data else None) or [])

    def _place_paper(self, kind: str, plan: dict, side: str, row: dict, now: str) -> dict:
        """Paper option order: filled at once at the live price — never touches Upstox."""
        price = float(plan.get("ltp") or plan["price"])
        fill = self.paper_executor.fill(side, plan["qty"], price)
        row.update(status=OrderLogStatus.PAPER_FILLED, order_id=fill["order_id"], message=fill["message"],
                   broker_status="paper: filled", price=price, value=round(price * plan["qty"], 2))
        order_row = self.repos.orders.add(row)
        if kind in (KIND_BUY, KIND_EQ_BUY):
            row["position_id"] = self.repos.options.add({
                "strategy": "ema", "mode": ORDER_MODE_PAPER, "segment": plan.get("segment") or "option", "underlying": plan["underlying"], "instrument_key": plan["instrument_key"],
                "trading_symbol": plan["trading_symbol"], "option_type": plan["option_type"], "strike": plan["strike"],
                "expiry": plan["expiry"], "lot_size": plan["lot_size"], "lots": plan["lots"], "qty": plan["qty"],
                "product": plan["product"], "signal": plan["signal"], "signal_time": plan["signal_time"],
                "limit_price": plan["price"], "entry_price": price, "entry_order_id": fill["order_id"], "entry_order_row": order_row,
                "status": OptStatus.OPEN, "created_at": now, "opened_at": now, "updated_at": now, "note": "paper: bought"})
        else:
            p = self.repos.options.get(plan["position_id"])
            self.repos.options.update(plan["position_id"], exit_order_id=fill["order_id"], exit_order_row=order_row)
            self._close({**p, "exit_order_row": order_row}, price, "paper: sold", now)
            row["position_id"] = plan["position_id"]
        return row

    def place(self, token: str) -> dict:
        pv = ConfirmationTokens.redeem(token)
        if pv.get("kind") not in (KIND_BUY, KIND_EXIT, KIND_EQ_BUY):
            raise OrderError("This confirmation isn't for an EMA option order — preview it again")
        if pv.get("mode", ORDER_MODE_LIVE) != self.mode:
            raise OrderError(f"The app switched to {self.mode} trading after this preview — preview the order again")
        plan, side = pv["plan"], pv["action"]
        now = now_ist().isoformat(timespec="seconds")
        row = {"time": now, "mode": self.mode, "strategy": "ema", "action": side, "symbol": pv["symbol"],
               "qty": plan["qty"], "price": plan["price"], "value": plan["value"]}
        if self.paper:
            return self._place_paper(pv["kind"], plan, side, row, now)
        try:
            order_id = self._send(plan, side)
        except Exception as exc:
            body = getattr(exc, "body", None)
            row.update(status=OrderLogStatus.FAILED, message=f"{exc.__class__.__name__}: {body or exc}"[:Limits.ORDER_MESSAGE_MAX])
            self.repos.orders.add(row)
            raise OrderError(f"Upstox rejected the order: {row['message']}") from exc
        row.update(status=OrderLogStatus.BUY_PLACED if side == Side.BUY else OrderLogStatus.SELL_PLACED, order_id=order_id,
                   message=f"limit {side.lower()} {plan['qty']} @ ₹{plan['price']:,.2f}")
        order_row = self.repos.orders.add(row)
        if pv["kind"] in (KIND_BUY, KIND_EQ_BUY):
            row["position_id"] = self.repos.options.add({
                "strategy": "ema", "segment": plan.get("segment") or "option", "underlying": plan["underlying"], "instrument_key": plan["instrument_key"],
                "trading_symbol": plan["trading_symbol"], "option_type": plan["option_type"], "strike": plan["strike"],
                "expiry": plan["expiry"], "lot_size": plan["lot_size"], "lots": plan["lots"], "qty": plan["qty"],
                "product": plan["product"], "signal": plan["signal"], "signal_time": plan["signal_time"],
                "limit_price": plan["price"], "entry_order_id": order_id, "entry_order_row": order_row,
                "status": OptStatus.PENDING, "created_at": now, "updated_at": now})
        else:
            self.repos.options.update(plan["position_id"], status=OptStatus.EXITING, exit_order_id=order_id,
                                      exit_order_row=order_row, updated_at=now)
            row["position_id"] = plan["position_id"]
        return row
