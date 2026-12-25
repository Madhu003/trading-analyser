"""
Crypto (Mudrex futures) by hand: preview → confirm → place, in the app's trading mode.

  live  : a real Mudrex INR futures order (isolated margin, exchange-side stop-loss) — only after you confirm
  paper : a virtual account kept in the crypto state (its own ₹ balance), filled at the live Mudrex price

Prices are read live from Mudrex's public kline feed (the latest 1-minute candle) on every preview / list.
"""
from __future__ import annotations

import logging
import time
import uuid
from typing import Any

from screener.constants import LOGGER_NAME, ORDER_MODE_PAPER
from screener.orders import Check, ConfirmationTokens, OrderError

from .backtester import fetch_klines
from .bot import DryRunExchange, LiveExchange, StateStore, _ceil_step, _floor_step, _fmt, utc_now
from .config import MAX_LEVERAGE, MAX_MARGIN_INR, CryptoConfig, api_secret

log = logging.getLogger(LOGGER_NAME)

KIND_OPEN, KIND_CLOSE = "crypto_manual_open", "crypto_manual_close"
PAPER_START_INR = 100_000.0
SIDES = ("LONG", "SHORT")


def live_price(symbol: str) -> float:
    """The latest traded price (close of the current 1-minute candle) from Mudrex — never cached."""
    now = int(time.time())
    df = fetch_klines(symbol, "1m", 60, now - 300, now)
    if df.empty:
        raise OrderError(f"No live price for {symbol} from Mudrex")
    return float(df["close"].iloc[-1])


class ManualCrypto:
    def __init__(self, repos, mode: str, store: StateStore | None = None, price=live_price):
        self.repos, self.mode = repos, mode
        self.paper = mode == ORDER_MODE_PAPER
        self.store = store or StateStore(repos)
        self.price = price
        self.cfg = CryptoConfig(trade_currency="INR")

    # ------------------------------------------------------------ exchanges
    def _live(self) -> LiveExchange:
        secret, _ = api_secret(self.repos)
        if not secret:
            raise OrderError("Connect Mudrex first")
        return LiveExchange(secret, "INR")

    def _paper_book(self, st: dict) -> dict:
        book = st.setdefault("manual_paper", {})
        if "balance" not in book:
            book.update(balance=PAPER_START_INR, start_balance=PAPER_START_INR)
        return book

    def _paper_ex(self, st: dict) -> DryRunExchange:
        return DryRunExchange(self._paper_book(st), self.cfg)

    # ------------------------------------------------------------ positions (live P&L)
    def positions(self) -> dict:
        prices: dict[str, float] = {}

        def px(sym: str) -> float | None:
            if sym not in prices:
                try:
                    prices[sym] = self.price(sym)
                except Exception:
                    return None
            return prices[sym]

        if self.paper:
            st = self.store.load()
            book = st.get("manual_paper") or {"balance": PAPER_START_INR, "positions": {}, "closed": []}
            rows = [self._view(p, px(p["symbol"]), fx=self.cfg.usdt_inr) for p in (book.get("positions") or {}).values()]
            return {"mode": self.mode, "balance": book.get("balance", PAPER_START_INR), "positions": rows,
                    "closed": (book.get("closed") or [])[:30]}
        ex = self._live()
        rows = [self._view(p, px(str(p.get("symbol")))) for p in ex.positions()]
        try:
            closed = ex.history(30)
        except Exception as exc:           # history is a nice-to-have: never break the open list
            log.warning("[CRYPTO] closed-position history unavailable: %s", exc)
            closed = []
        return {"mode": self.mode, "balance": ex.balance(), "positions": rows, "closed": closed}

    @staticmethod
    def _view(p: dict, ltp: float | None, fx: float = 1.0) -> dict:
        entry, qty = float(p.get("entry_price") or 0), float(p.get("quantity") or 0)
        long = str(p.get("order_type", "LONG")).upper() == "LONG"
        pnl = None
        if ltp and entry:
            pnl = round(((ltp - entry) if long else (entry - ltp)) * qty * fx, 2)
        if p.get("unrealized_pnl") not in (None, ""):        # live: Mudrex's own number
            pnl = float(p["unrealized_pnl"])
        sl = p.get("stoploss")
        return {"id": p.get("position_id") or p.get("id"), "symbol": p.get("symbol"), "side": "LONG" if long else "SHORT",
                "quantity": qty, "entry_price": entry, "ltp": ltp, "pnl": pnl, "leverage": p.get("leverage"),
                "stop_loss": (sl.get("price") if isinstance(sl, dict) else sl) or p.get("stoploss_price"),
                "opened_at": p.get("created_at")}

    # ------------------------------------------------------------ open: preview → place
    def preview_open(self, raw: dict[str, Any]) -> dict:
        sym = str(raw.get("symbol") or "").upper().strip()
        side = str(raw.get("side") or "").upper()
        try:
            margin = float(raw.get("margin") or 0)
            lev = int(raw.get("leverage") or 1)
            sl_pct = float(raw.get("stop_loss_pct") or 0)
            # trailing stop, % behind the best price since entry: blank = the stop-loss %, 0 = off
            trail_pct = sl_pct if raw.get("trail_pct") in (None, "") else float(raw.get("trail_pct"))
        except (TypeError, ValueError):
            raise OrderError("Margin, leverage and stop-loss must be numbers")
        if not sym.endswith("USDT") or not sym[:-4].isalnum():
            raise OrderError("Pick a coin, e.g. BTCUSDT")
        if side not in SIDES:
            raise OrderError("Side must be LONG (buy) or SHORT (sell)")
        checks: list[Check] = []
        price = self.price(sym)
        st = self.store.load()
        if self.paper:
            ex, balance = None, float(self._paper_book(dict(st)).get("balance", PAPER_START_INR))
            asset = DryRunExchange.DEFAULT_ASSET
            has_pos = sym in ((st.get("manual_paper") or {}).get("positions") or {})
        else:
            ex = self._live()
            balance, asset = ex.balance(), ex.asset(sym)
            has_pos = ex.position(sym) is not None
        num = lambda k, d=0.0: float(asset.get(k) or d)  # noqa: E731
        qstep, pstep = num("quantity_step", 0.001), num("price_step", 0.01)
        max_lev = int(min(MAX_LEVERAGE, num("max_leverage", MAX_LEVERAGE) or MAX_LEVERAGE))
        fx = self.cfg.usdt_inr
        qty = _floor_step(margin / fx * lev / price, qstep) if margin > 0 and lev > 0 else 0.0
        stop = None
        if sl_pct > 0:
            stop = _floor_step(price * (1 - sl_pct / 100), pstep) if side == "LONG" else _ceil_step(price * (1 + sl_pct / 100), pstep)
        checks += [
            Check("Account", True, True, "paper — virtual money, nothing is sent to Mudrex" if self.paper else "Mudrex connected (API secret accepted)"),
            Check("Leverage", 1 <= lev <= max_lev, True, f"{lev}x (allowed 1–{max_lev}x, isolated margin)"),
            Check("Margin", 0 < margin <= MAX_MARGIN_INR, True, f"₹{margin:,.0f} (limit ₹{MAX_MARGIN_INR:,.0f} per trade)"),
            Check("Funds", margin <= balance, True, f"₹{margin:,.0f} vs ₹{balance:,.2f} in the {'paper' if self.paper else 'Futures'} wallet"),
            Check("Stop-loss", 0.2 <= sl_pct <= 50, True, f"{sl_pct:g}% → {_fmt(stop, pstep) if stop else '—'} (placed on the exchange)"
                  if not self.paper else f"{sl_pct:g}% → {_fmt(stop, pstep) if stop else '—'} (watched against the live price)"),
            Check("Trailing stop", 0 <= trail_pct <= 50, True,
                  f"stop follows the price, {trail_pct:g}% behind the best price since entry (only ever tightens)"
                  if trail_pct > 0 else "off — the stop stays where it is"),
            Check("Size", qty >= num("min_contract") and qty > 0 and qty * price >= num("min_notional_value"), True,
                  f"{_fmt(qty, qstep) if qty else 0} {sym[:-4]} ≈ {qty * price:,.2f} USDT (min {asset.get('min_contract')} / "
                  f"{asset.get('min_notional_value')} USDT)"),
            Check("No open position", not has_pos, True, f"close the open {sym} position first" if has_pos else f"no {sym} position open"),
        ]
        bot = st.get("config") or {}
        if st.get("running") and sym in (bot.get("symbols") or []):
            checks.append(Check("Crypto bot", False, False, f"the bot also trades {sym}: it may close this position on an opposite 9/21 crossover"))
        plan = {"symbol": sym, "side": side, "quantity": _fmt(qty, qstep) if qty else "0", "price": price, "leverage": lev,
                "margin": round(margin, 2), "stop_loss": _fmt(stop, pstep) if stop else None, "stop_loss_pct": sl_pct,
                "trail_pct": trail_pct,
                "max_loss_inr": round(qty * abs(price - (stop or price)) * fx, 2)}
        return self._finish(KIND_OPEN, f"{'BUY / LONG' if side == 'LONG' else 'SELL / SHORT'}", sym, plan, checks)

    def _finish(self, kind: str, action: str, sym: str, plan: dict, checks: list[Check]) -> dict:
        out = [c.to_dict() for c in checks]
        blocked = [c["check"] for c in out if c["blocking"] and not c["ok"]]
        pv = {"kind": kind, "mode": self.mode, "action": action, "symbol": sym, "plan": plan, "checks": out, "blocked_by": blocked}
        if not blocked:
            pv.update(confirm_token=ConfirmationTokens.issue(pv), expires_in=ConfirmationTokens.TTL)
        return pv

    def _redeem(self, token: str, kind: str) -> dict:
        pv = ConfirmationTokens.redeem(token, kind)
        if pv["mode"] != self.mode:
            raise OrderError(f"The app switched to {self.mode} trading after this preview — preview again")
        return pv

    def _log(self, st: dict, message: str, level: str, sym: str, data: Any = None) -> None:
        from .bot import CryptoBot

        CryptoBot(self.store).event(st, f"[by hand{' · paper' if self.paper else ''}] {message}", level, sym, data)

    def place_open(self, token: str) -> dict:
        pv = self._redeem(token, KIND_OPEN)
        p = pv["plan"]
        sym, side = p["symbol"], p["side"]
        payload = {"quantity": p["quantity"], "order_type": side, "trigger_type": "MARKET",
                   "is_stoploss": bool(p["stop_loss"]), "stoploss_price": p["stop_loss"],
                   "client_order_id": f"hand-{sym}-{uuid.uuid4().hex[:10]}"}
        if self.paper:
            price = self.price(sym)

            def run(st: dict) -> None:
                ex = self._paper_ex(st)
                ex.set_leverage(sym, p["leverage"], "ISOLATED")
                res = ex.place_order(sym, {**payload, "_price": price, "_candle_time": utc_now().isoformat()})
                st["manual_paper"]["positions"][sym]["manual"] = True
                self._remember_trail(st, p, price)
                self._log(st, f"{side} {p['quantity']} {sym} at ~{price:,}", "trade", sym, res)
            self.store.update(run)
            return {"ok": True, "mode": self.mode, **self.positions()}

        ex = self._live()
        cur = ex.leverage(sym)
        if not cur or int(float(cur.get("leverage") or 0)) != p["leverage"] or cur.get("margin_type", "ISOLATED") != "ISOLATED":
            ex.set_leverage(sym, p["leverage"], "ISOLATED")
            cur = ex.leverage(sym)
            if not cur or int(float(cur.get("leverage") or 0)) != p["leverage"] or cur.get("margin_type") != "ISOLATED":
                raise OrderError(f"Mudrex didn't confirm {p['leverage']}x isolated margin — nothing was ordered")
        try:
            res = ex.place_order(sym, payload)
        except Exception as exc:
            self.store.update(lambda st: self._log(st, f"{side} {sym} rejected: {exc}", "error", sym))
            raise OrderError(f"Mudrex rejected the order: {exc}") from exc
        def done(st: dict) -> None:
            self._remember_trail(st, p, p["price"])
            self._log(st, f"{side} {p['quantity']} {sym} placed, stop {p['stop_loss']}"
                          + (f", trailing {p['trail_pct']:g}%" if p.get("trail_pct") else ""), "trade", sym, res)
        self.store.update(done)
        return {"ok": True, "mode": self.mode, "order": res}

    # ------------------------------------------------------------ trailing stop-loss
    def _remember_trail(self, st: dict, p: dict, price: float) -> None:
        trails = st.setdefault("manual_trails", {}).setdefault(self.mode, {})
        if p.get("trail_pct") and p.get("stop_loss"):
            trails[p["symbol"]] = {"side": p["side"], "trail_pct": float(p["trail_pct"]), "best": float(price),
                                   "initial": float(p["stop_loss"])}
        else:
            trails.pop(p["symbol"], None)

    def trail_stops(self) -> list[str]:
        """Move the stops of positions opened by hand with a trailing stop: trail_pct behind the best price since entry,
        only ever tighter. Paper: the recorded stop; live: the Mudrex stop-loss order. Returns the symbols moved."""
        from . import risk

        st0 = self.store.load()
        trails = ((st0.get("manual_trails") or {}).get(self.mode) or {})
        if not self.paper:          # live: the Mudrex account is read at most every 30 s
            if time.time() - float((st0.get("manual_trails") or {}).get("live_at") or 0) < 30:
                return []
            self.store.update(lambda st: st.setdefault("manual_trails", {}).update(live_at=time.time()))
        moved = []
        for sym, rec in list(trails.items()):
            try:
                ltp = self.price(sym)
            except Exception:
                continue
            long = rec["side"] == "LONG"
            best = max(float(rec["best"]), ltp) if long else min(float(rec["best"]), ltp)

            def run(st: dict, sym=sym, best=best) -> None:
                recs = (st.get("manual_trails") or {}).get(self.mode) or {}
                r = recs.get(sym)
                if not r:
                    return
                r["best"] = best
                ex = self._paper_ex(st) if self.paper else self._live()
                pos = ex.position(sym)
                if not pos or str(pos.get("order_type", r["side"])).upper() != r["side"]:
                    recs.pop(sym, None)                  # closed (or flipped): nothing left to trail
                    return
                pstep = float((DryRunExchange.DEFAULT_ASSET if self.paper else ex.asset(sym)).get("price_step") or 0.01)
                new = risk.trailing_stop(r["side"], best, best * r["trail_pct"] / 100, risk.stop_price(pos), pstep)
                if new is None:
                    return
                try:
                    (ex.set_stop if self.paper else ex.move_stop)(pos, new, pstep)
                except Exception as exc:
                    recs.pop(sym, None)                  # don't retry every few seconds; the current stop stays
                    self._log(st, f"couldn't move the trailing stop on {sym}: {exc} — the current stop stays", "warn", sym)
                    return
                moved.append(sym)
                self._log(st, f"trailing stop on {sym} moved to {_fmt(new, pstep)} (best {best:,})", "info", sym)
            self.store.update(run)
        return moved

    # ------------------------------------------------------------ close: preview → place
    def preview_close(self, symbol: str) -> dict:
        sym = symbol.upper()
        pos = next((r for r in self.positions()["positions"] if r["symbol"] == sym), None)
        checks = [Check("Open position", pos is not None, True, f"{pos['side']} {pos['quantity']:g} {sym}" if pos else f"no open {sym} position")]
        st = self.store.load()
        if pos and st.get("running") and sym in ((st.get("config") or {}).get("symbols") or []):
            checks.append(Check("Crypto bot", True, False, f"the bot trades {sym} too — this closes the position whoever opened it"))
        plan = {"symbol": sym, **({k: pos[k] for k in ("side", "quantity", "entry_price", "ltp", "pnl", "id")} if pos else {})}
        return self._finish(KIND_CLOSE, "CLOSE", sym, plan, checks)

    def place_close(self, token: str) -> dict:
        pv = self._redeem(token, KIND_CLOSE)
        sym = pv["symbol"]
        if self.paper:
            price = self.price(sym)

            def run(st: dict) -> None:
                ex = self._paper_ex(st)
                pos = ex.position(sym)
                if not pos:
                    raise OrderError(f"No open paper {sym} position")
                res = ex.close_position(pos, price, "Closed by hand")
                self._log(st, f"closed {sym} at ~{price:,} · P&L ₹{res.get('pnl', 0):,.2f}", "trade", sym, res)
            self.store.update(run)
            return {"ok": True, "mode": self.mode, **self.positions()}
        ex = self._live()
        pos = ex.position(sym)
        if not pos:
            raise OrderError(f"No open {sym} position on Mudrex")
        res = ex.close_position(pos)
        self.store.update(lambda st: self._log(st, f"closed {sym}", "trade", sym, res))
        return {"ok": True, "mode": self.mode, "order": res}

    def check_paper_stops(self) -> list[str]:
        """Paper stop-losses: closed when the live price crosses them (the exchange does this for real orders)."""
        if not self.paper:
            return []
        self.trail_stops()
        st = self.store.load()
        open_ = list(((st.get("manual_paper") or {}).get("positions") or {}).values())
        trails = ((st.get("manual_trails") or {}).get(self.mode) or {})
        hits = []
        for p in open_:
            sl = float((p.get("stoploss") or {}).get("price") or 0)
            try:
                ltp = self.price(p["symbol"])
            except Exception:
                continue
            if sl and ((p["order_type"] == "LONG" and ltp <= sl) or (p["order_type"] == "SHORT" and ltp >= sl)):
                rec = trails.get(p["symbol"])
                hits.append((p["symbol"], ltp, "Trailing stop" if rec and sl != float(rec["initial"]) else "Stop-loss"))
        for sym, ltp, why in hits:
            def run(st: dict, sym=sym, ltp=ltp, why=why) -> None:
                ex = self._paper_ex(st)
                pos = ex.position(sym)
                if pos:
                    res = ex.close_position(pos, ltp, why)
                    ((st.get("manual_trails") or {}).get(self.mode) or {}).pop(sym, None)
                    self._log(st, f"{why.lower()} hit on {sym} at ~{ltp:,} · P&L ₹{res.get('pnl', 0):,.2f}", "trade", sym, res)
            self.store.update(run)
        return [s for s, _, _ in hits]

    def reset_paper(self) -> dict:
        def run(st: dict) -> None:
            st["manual_paper"] = {"balance": PAPER_START_INR, "start_balance": PAPER_START_INR, "positions": {}, "closed": []}
        self.store.update(run)
        return self.positions()
