"""
24/7 crypto futures bot on Mudrex — 9/21 EMA crossover with a 200 EMA trend filter.

    python -m crypto.bot            # the loop on its own (the app runs the same loop when you press Start)
    python -m crypto.bot --once     # one pass now, then exit

Every candle (1h by default), 2 seconds after it closes (UTC):
  1. fetch the latest candles and drop the one still forming — signals use CLOSED candles only
  2. for each symbol, read the open position FIRST (so an order is never duplicated)
  3. LONG  entry: EMA9 crosses above EMA21 on the last closed candle AND close > EMA200
     SHORT entry: EMA9 crosses below EMA21 on the last closed candle AND close < EMA200
     exit: the opposite 9/21 crossover closes the position (and may open the other way)
  4. before opening: ISOLATED margin and leverage (never above CRYPTO_MAX_LEVERAGE / the asset's maximum)
  5. the market order carries an exchange-side stop-loss (is_stoploss) 2 × ATR(14) from the entry price

DRY_RUN (default) never sends an order: it logs the exact payload and keeps virtual positions instead.
Every signal, payload and error goes to the console and to backend/logs/trading_bot.log.
Orders go through the official SDK (mudrex-sdk, TradeClient) with exponential backoff on rate limits / network
drops; a placed order is never blindly resent — its client_order_id is looked up first.
"""
from __future__ import annotations

import argparse
import json
import logging
import math
import os
import socket
import time
import uuid
from datetime import datetime, timezone
from threading import Lock
from typing import Any, Callable

import pandas as pd

from screener.constants import IST

from . import risk

from .backtester import add_indicators, closed_only, fetch_klines, http_status, latest_signal, with_backoff
from .config import (
    CANDLE_CLOSE_DELAY_S, DRY_RUN_BALANCE_INR, MAX_LEVERAGE, CryptoConfig, api_secret, setup_logging,
)

log = setup_logging(console=os.getenv("CRYPTO_LOG_CONSOLE", "1") != "0")

STATE_KEY = "crypto_bot"
BOT_IDS = ("donchian", "supertrend", "momentum", "ema")     # one bot per strategy: they run side by side, each with its own state


def state_key(bot: str) -> str:
    """The 9/21 EMA bot keeps the original key (so a bot started before strategies existed carries on); the others get their own."""
    return STATE_KEY if bot == "ema" else f"{STATE_KEY}:{bot}"
MAX_EVENTS = 300
HEARTBEAT_STALE_S = 120


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds")


def _floor_step(x: float, step: float) -> float:
    return math.floor(x / step + 1e-9) * step if step > 0 else x


def _ceil_step(x: float, step: float) -> float:
    return math.ceil(x / step - 1e-9) * step if step > 0 else x


def _fmt(x: float, step: float) -> str:
    """A number as a string with as many decimals as the step allows (the API wants strings)."""
    decimals = max(0, -int(math.floor(math.log10(step)))) if 0 < step < 1 else 0
    return f"{x:.{decimals}f}"


# ─────────────────────────────────────────────────────────────── state (shared with the app)
class StateStore:
    """The bot's state as JSON in the app database (kv table), so the app shows it and a restart resumes it."""

    _lock = Lock()

    def __init__(self, repos=None, bot: str = "ema"):
        self._repos, self.bot = repos, bot

    @property
    def repos(self):
        if self._repos is None:
            from screener.repositories import Repositories

            self._repos = Repositories.for_schema(None)
        return self._repos

    def load(self) -> dict:
        raw, _ = self.repos.kv.get(state_key(self.bot))
        try:
            st = json.loads(raw) if raw else {}
        except ValueError:
            return {}
        if st.get("config") and "strategy" not in st["config"]:
            st["config"]["strategy"] = self.bot if self.bot != "ema" else "ema"      # a bot saved before strategies existed keeps trading the 9/21 EMA it was started with
        return st

    def update(self, fn: Callable[[dict], None]) -> dict:
        """Read, change and save in one go (so a Stop pressed meanwhile is never overwritten)."""
        with self._lock:
            st = self.load()
            fn(st)
            self.repos.kv.set(state_key(self.bot), json.dumps(st, default=str))
            return st


# ─────────────────────────────────────────────────────────────── exchanges
class LiveExchange:
    """Real Mudrex account through the official SDK. Reads retry with backoff; orders are never sent twice."""

    def __init__(self, secret: str, currency: str):
        from mudrex import TradeClient

        self.c = TradeClient(api_secret=secret, trade_currency=currency, timeout=15, max_retries=3)
        self.currency = currency
        self._assets: dict[str, tuple[float, dict]] = {}
        self._pos: tuple[float, list[dict]] | None = None   # one positions read serves a whole tick (5 s)

    def _call(self, what: str, fn):
        return with_backoff(fn, what=what)

    def balance(self) -> float:
        f = self._call("funds", self.c.get_available_funds)
        return float(f["balance"])

    def spot(self) -> dict:
        """Spot wallet in the client's currency (deposits land here): total, withdrawable (= can move to futures)."""
        return dict(self._call("spot funds", lambda: self.c.get_wallet_funds()) or {})

    def transfer_inr(self, amount: str, to_futures: bool) -> dict:
        """
        Move INR between the Spot and Futures wallets (POST /fapi/v1/futures/transfers/inr — instant, no fee).
        The SDK's transfer() is USDT-only. Never retried blindly: a POST that may have reached Mudrex is not resent.
        """
        body = {"amount": amount, "from_wallet_type": "SPOT" if to_futures else "FUTURES",
                "to_wallet_type": "FUTURES" if to_futures else "SPOT"}
        log.warning("[TRANSFER] INR %s → %s ₹%s", body["from_wallet_type"], body["to_wallet_type"], amount)
        res = with_backoff(lambda: self.c._post("/futures/transfers/inr", body=body), what="INR transfer",
                           retry_if=lambda e: http_status(e) == 429)
        return dict(res or {})

    def positions(self, fresh: bool = False) -> list[dict]:
        cached = getattr(self, "_pos", None)
        if not fresh and cached and time.time() - cached[0] < 5:
            return cached[1]
        rows = [dict(r) for r in (self._call("positions", lambda: self.c.get_positions(limit=100)) or [])]
        self._pos = (time.time(), rows)
        return rows

    def history(self, limit: int = 30) -> list[dict]:
        """Closed / liquidated positions, newest first, in the same shape as the dry-run `closed` rows."""
        raw = self._call("position history", lambda: self.c.get_position_history(limit=limit)) or []
        out = []
        for r in raw:
            r = dict(r)
            pick = lambda *k: next((r[x] for x in k if r.get(x) not in (None, "")), None)   # noqa: E731
            out.append({
                "id": pick("position_id", "id"), "symbol": str(pick("symbol") or ""), "order_type": str(pick("order_type", "side") or "LONG").upper(),
                "quantity": pick("quantity", "qty") or "0", "entry_price": pick("entry_price", "avg_entry_price") or "0",
                "exit_price": pick("exit_price", "close_price", "avg_exit_price", "closed_price"),
                "pnl": float(pick("realized_pnl", "realised_pnl", "pnl", "net_pnl") or 0),
                "closed_at": pick("closed_at", "updated_at", "created_at"),
                "reason": "Liquidated" if str(pick("status") or "").upper().startswith("LIQ") else (pick("close_reason", "reason") or "Closed"),
                "leverage": pick("leverage"),
            })
        return out

    def position(self, symbol: str) -> dict | None:
        """The open position in this symbol. GET /futures/positions lists OPEN positions only, so any row counts."""
        return next((p for p in self.positions() if str(p.get("symbol", "")).upper() == symbol), None)

    def asset(self, symbol: str) -> dict:
        hit = self._assets.get(symbol)
        if hit and time.time() - hit[0] < 3600:
            return hit[1]
        a = dict(self._call(f"asset {symbol}", lambda: self.c.get_future(symbol)))
        self._assets[symbol] = (time.time(), a)
        return a

    def leverage(self, symbol: str) -> dict | None:
        from mudrex import MudrexAPIError

        try:
            res = self._call(f"leverage {symbol}", lambda: self.c.get_leverage(symbol))
            return dict(res) if res else None
        except MudrexAPIError as exc:
            # never set for this currency (4xx): treated as "not set" — the bot then sets it and reads it back,
            # and refuses to trade unless the read-back shows the leverage and ISOLATED
            if (http_status(exc) or 0) in (400, 404):
                log.info("[LEVERAGE] %s not set yet (%s)", symbol, exc)
                return None
            raise

    def set_leverage(self, symbol: str, leverage: int, margin_type: str) -> dict:
        return dict(self._call(f"set leverage {symbol}",
                               lambda: self.c.set_leverage(symbol, leverage=str(leverage), margin_type=margin_type)))

    def place_order(self, symbol: str, payload: dict) -> dict:
        """POST /fapi/v2/futures/order. A 429 / 423 was rejected before processing, so only those are retried."""
        from mudrex import MudrexAPIError, MudrexRequestError

        coid = payload["client_order_id"]
        self._pos = None
        try:
            return dict(with_backoff(lambda: self.c.place_order(symbol, **payload), what=f"order {symbol}",
                                     retry_if=lambda e: http_status(e) in (429, 423)))
        except MudrexAPIError as exc:
            if http_status(exc) == 409:      # this client_order_id was already accepted: the order exists
                log.warning("[ORDER] %s %s already placed (409) — not sending again", symbol, coid)
                return dict(self.c.get_order_detail(client_order_id=coid))
            raise
        except MudrexRequestError:
            # the request may have reached Mudrex: look it up instead of resending
            log.warning("[ORDER] %s network error after sending — looking up %s", symbol, coid)
            time.sleep(2)
            return dict(self._call(f"order lookup {coid}", lambda: self.c.get_order_detail(client_order_id=coid)))

    def close_position(self, pos: dict, price: float | None = None, reason: str = "") -> dict:
        from mudrex import MudrexAPIError

        pid = pos.get("position_id") or pos.get("id")
        self._pos = None
        try:
            return dict(self._call(f"close {pos.get('symbol')}", lambda: self.c.close_position(pid)) or {})
        except MudrexAPIError:
            # e.g. the stop-loss already closed it: fine if it is no longer listed as open
            if self.position(str(pos.get("symbol", ""))) is None:
                return {"position_id": pid, "status": "ALREADY_CLOSED"}
            raise

    def set_stop(self, pos: dict, price: float, pstep: float) -> dict:
        """Put a stop-loss back on an open position (POST /futures/positions/{id}/riskorder)."""
        pid = pos.get("position_id") or pos.get("id")
        coid = f"sl-{str(pid)[-12:]}-{int(time.time()) // 60}"[:64]
        self._pos = None
        return dict(with_backoff(lambda: self.c.place_risk_order(pid, is_stoploss=True, stoploss_price=_fmt(price, pstep),
                                                                 stoploss_client_order_id=coid),
                                 what=f"stop {pos.get('symbol')}", retry_if=lambda e: http_status(e) in (429, 423)))

    def move_stop(self, pos: dict, price: float, pstep: float) -> dict:
        """Amend the existing stop-loss (needs its order id from the position row)."""
        pid = pos.get("position_id") or pos.get("id")
        oid = (pos.get("stoploss") or {}).get("order_id") if isinstance(pos.get("stoploss"), dict) else None
        if not oid:
            raise RuntimeError("the position row has no stop-loss order id — can't move the stop")
        self._pos = None
        return dict(with_backoff(lambda: self.c.amend_risk_order(pid, is_stoploss=True, stoploss_order_id=oid,
                                                                 stoploss_price=_fmt(price, pstep)),
                                 what=f"move stop {pos.get('symbol')}", retry_if=lambda e: http_status(e) in (429, 423)))

    def closed_rows(self) -> list[dict]:
        return self.history(30)

    def wait_closed(self, symbol: str, tries: int = 6) -> bool:
        for _ in range(tries):
            self._pos = None
            if self.position(symbol) is None:
                return True
            time.sleep(1.5)
        return False

    def check_stops(self, symbol: str, candles: pd.DataFrame, cfg: CryptoConfig) -> None:
        """Live stops are on the exchange — nothing to simulate."""


class DryRunExchange:
    """
    DRY RUN: nothing is sent. With a connected account it READS the real balance / contract rules / leverage;
    positions are virtual (kept in the bot state) and stop-losses are simulated on candle lows / highs.
    """

    DEFAULT_ASSET = {"quantity_step": "0.001", "price_step": "0.1", "min_contract": "0.001", "max_contract": "1000",
                     "min_notional_value": "5", "max_leverage": "50", "min_leverage": "1"}

    def __init__(self, paper: dict, cfg: CryptoConfig, reader: LiveExchange | None = None):
        self.paper, self.cfg, self.reader = paper, cfg, reader
        paper.setdefault("positions", {})
        paper.setdefault("closed", [])
        paper.setdefault("leverage", {})
        if "balance" not in paper:
            try:
                paper["balance"] = reader.balance() if reader else DRY_RUN_BALANCE_INR
            except Exception as exc:
                log.warning("[DRY RUN] couldn't read the real balance (%s) — using ₹%s", exc, DRY_RUN_BALANCE_INR)
                paper["balance"] = DRY_RUN_BALANCE_INR
            paper["start_balance"] = paper["balance"]

    def balance(self) -> float:
        return float(self.paper["balance"])

    def positions(self) -> list[dict]:
        return list(self.paper["positions"].values())

    def position(self, symbol: str) -> dict | None:
        return self.paper["positions"].get(symbol)

    def asset(self, symbol: str) -> dict:
        if self.reader:
            try:
                return self.reader.asset(symbol)
            except Exception as exc:
                log.warning("[DRY RUN] contract rules for %s unavailable (%s) — using defaults", symbol, exc)
        return dict(self.DEFAULT_ASSET)

    def leverage(self, symbol: str) -> dict | None:
        lev = self.paper["leverage"].get(symbol)
        return {"leverage": str(lev), "margin_type": "ISOLATED"} if lev else None

    def set_leverage(self, symbol: str, leverage: int, margin_type: str) -> dict:
        log.info("[DRY RUN] would set %s leverage %sx %s", symbol, leverage, margin_type)
        self.paper["leverage"][symbol] = leverage
        return {"leverage": str(leverage), "margin_type": margin_type}

    def _fx(self) -> float:
        return self.cfg.usdt_inr if self.cfg.trade_currency == "INR" else 1.0

    def place_order(self, symbol: str, payload: dict) -> dict:
        price = float(payload["_price"])
        slip = self.cfg.slippage_pct / 100
        side = payload["order_type"]
        entry = price * (1 + slip) if side == "LONG" else price * (1 - slip)
        qty = float(payload["quantity"])
        fee = entry * qty * self.cfg.fee_round_trip_pct / 2 / 100 * self._fx()
        pid = f"dry-{uuid.uuid4().hex[:12]}"
        self.paper["positions"][symbol] = {
            "id": pid, "position_id": pid, "symbol": symbol, "order_type": side, "status": "OPEN",
            "quantity": payload["quantity"], "entry_price": f"{entry:.6f}", "leverage": str(self.paper["leverage"].get(symbol, "")),
            "stoploss": {"price": payload["stoploss_price"]}, "created_at": utc_now().isoformat(timespec="seconds"),
            "entry_fee": round(fee, 2), "candle_time": payload["_candle_time"], "trade_currency": self.cfg.trade_currency,
        }
        self.paper["balance"] = round(self.balance() - fee, 2)
        return {"order_id": f"dry-order-{uuid.uuid4().hex[:8]}", "position_id": pid, "status": "DRY_RUN"}

    def close_position(self, pos: dict, price: float | None = None, reason: str = "Opposite crossover") -> dict:
        symbol = pos["symbol"]
        p = self.paper["positions"].pop(symbol, None)
        if not p:
            return {"status": "ALREADY_CLOSED"}
        slip = self.cfg.slippage_pct / 100
        long = p["order_type"] == "LONG"
        px = float(price) * (1 - slip if long else 1 + slip)
        entry, qty, fx = float(p["entry_price"]), float(p["quantity"]), self._fx()
        gross = ((px - entry) if long else (entry - px)) * qty * fx
        fee = px * qty * self.cfg.fee_round_trip_pct / 2 / 100 * fx
        pnl = gross - fee - p.get("entry_fee", 0)
        self.paper["balance"] = round(self.balance() + gross - fee, 2)
        self.paper["closed"] = ([{**p, "exit_price": f"{px:.6f}", "closed_at": utc_now().isoformat(timespec="seconds"),
                                 "reason": reason, "pnl": round(pnl, 2)}] + self.paper["closed"])[:100]
        return {"position_id": p["id"], "status": "DRY_RUN", "pnl": round(pnl, 2)}

    def set_stop(self, pos: dict, price: float, pstep: float) -> dict:
        p = self.paper["positions"].get(pos["symbol"])
        if p:
            p["stoploss"] = {"price": _fmt(price, pstep)}
        return {"status": "DRY_RUN"}

    move_stop = set_stop

    def closed_rows(self) -> list[dict]:
        return list(self.paper.get("closed") or [])

    def wait_closed(self, symbol: str, tries: int = 1) -> bool:
        return self.position(symbol) is None

    def check_stops(self, symbol: str, candles: pd.DataFrame, cfg: CryptoConfig) -> dict | None:
        """Simulate the exchange-side stop on candles after the entry candle."""
        p = self.position(symbol)
        if not p:
            return None
        sl = float(p["stoploss"]["price"])
        after = candles[candles["time"] > pd.Timestamp(p["candle_time"])]
        for r in after.itertuples(index=False):
            hit = (r.low <= sl) if p["order_type"] == "LONG" else (r.high >= sl)
            if hit:
                gap = (r.open < sl) if p["order_type"] == "LONG" else (r.open > sl)
                return self.close_position(p, r.open if gap else sl, "Stop-loss" + (" (gap)" if gap else ""))
        return None


# ─────────────────────────────────────────────────────────────── the bot
class CryptoBot:
    """One pass = handle the latest closed candle of every symbol. Safe to call any number of times."""

    def __init__(self, store: StateStore | None = None, notify: Callable[[str, str], None] | None = None,
                 fetch: Callable[..., pd.DataFrame] = fetch_klines, exchange: Any = None):
        self.store = store or StateStore()
        self.notify = notify or (lambda title, body: None)
        self.fetch = fetch
        self._exchange = exchange          # tests inject a fake
        self._pre: dict[str, pd.DataFrame] = {}   # candles fetched before the state lock (in parallel)

    # ---------------------------------------------------------------- events
    def event(self, st: dict, message: str, level: str = "info", symbol: str | None = None, data: Any = None) -> None:
        getattr(log, {"error": "error", "warn": "warning", "trade": "warning"}.get(level, "info"))(
            "%s%s%s", f"[{symbol}] " if symbol else "", message, f" | {json.dumps(data, default=str)}" if data else "")
        st.setdefault("events", []).insert(0, {"time": utc_now().isoformat(timespec="seconds"), "level": level,
                                               "symbol": symbol, "message": message, **({"data": data} if data else {})})
        del st["events"][MAX_EVENTS:]

    def decide(self, sym: str, decision: str, reason: str, **kv) -> None:
        """One structured line per candle evaluation in the server log: why a trade was taken or skipped."""
        log.info("DECISION %s", json.dumps({"symbol": sym, "decision": decision, "reason": reason, **kv}, default=str))

    # ---------------------------------------------------------------- guards (run every few seconds while the bot runs)
    def guard(self, now: float | None = None) -> None:
        """Between candles: put back any missing stop-loss, move stops to break-even, and watch the day's loss."""
        now = time.time() if now is None else now
        if not self.store.load().get("running"):
            return

        def run(st: dict) -> None:
            if not st.get("running"):
                return
            cfg = CryptoConfig.from_dict(st.get("config"))
            if now - float(st.get("guard_at", 0)) < 30:      # the scheduler loops every 10 s; the account is read every 30 s
                return
            st["guard_at"] = now
            day = time.strftime("%Y-%m-%d", time.gmtime(now))
            if (st.get("day") or {}).get("date") != day:
                st["day"] = {"date": day}
                st.pop("locked", None)                 # a new UTC day lifts yesterday's lock
            try:
                ex = self.exchange(st, cfg)
                held = [p for p in ex.positions() if str(p.get("symbol", "")).upper() in cfg.symbols]
            except Exception as exc:
                if now - float(st["day"].get("err_at", 0)) > 600:      # say it once per 10 minutes, not every 10 s
                    st["day"]["err_at"] = now
                    self.event(st, f"Guard can't read the account: {exc}", "warn")
                return
            if not cfg.dry_run:
                self._protect(st, cfg, ex, held)
            if cfg.break_even_r > 0:
                self._break_even(st, cfg, ex, held, now)
            if cfg.trail_mult > 0:
                self._trail(st, cfg, ex, held, now)
            self._breaker(st, cfg, ex, held, now)

        self.store.update(run)

    def _protect(self, st: dict, cfg: CryptoConfig, ex, held: list[dict]) -> None:
        """Every open position needs an exchange-side stop. A missing one is put back at the stop the bot recorded
        when it opened the position; anything the bot did not open only gets an alert."""
        alerted = st.setdefault("orphan_alerted", {})
        for pos in held:
            sym = str(pos["symbol"]).upper()
            if not risk.missing_stop(pos):
                alerted.pop(sym, None)
                continue
            price = risk.stop_to_restore(pos, (st.get("stops") or {}).get(sym))
            if price is None:
                if not alerted.get(sym):
                    alerted[sym] = True
                    self.event(st, f"{pos.get('order_type')} position has NO stop-loss and the bot has no record of one — "
                                   f"set a stop in Mudrex or close it", "error", sym)
                    self.notify(f"Crypto: {sym} has no stop-loss", "Open position without a stop. Set one in Mudrex or close it.")
                continue
            try:
                pstep = float(ex.asset(sym).get("price_step") or 0.01)
                ex.set_stop(pos, price, pstep)
                self.event(st, f"Stop-loss was missing — placed it again at {_fmt(price, pstep)}", "warn", sym)
                self.notify(f"Crypto: stop-loss restored {sym}", f"{pos.get('order_type')} had no stop; placed at {_fmt(price, pstep)}")
            except Exception as exc:
                self.event(st, f"Stop-loss missing and re-placing it failed: {exc}", "error", sym)
                if not alerted.get(sym):
                    alerted[sym] = True
                    self.notify(f"Crypto: {sym} has NO stop-loss", f"Re-placing it failed: {exc}")

    def _break_even(self, st: dict, cfg: CryptoConfig, ex, held: list[dict], now: float) -> None:
        for pos in held:
            sym = str(pos["symbol"]).upper()
            rec = (st.get("stops") or {}).get(sym)
            if not rec or rec.get("be") or str(rec.get("side")) != str(pos.get("order_type")):
                continue
            try:
                px = float(self.fetch(sym, "1m", 60, int(now) - 300, int(now))["close"].iloc[-1])
                pstep = float(ex.asset(sym).get("price_step") or 0.01)
                new = risk.break_even_stop(pos, px, float(rec["initial"]), cfg.break_even_r, cfg.fee_round_trip_pct, pstep)
                if new is None:
                    continue
                ex.move_stop(pos, new, pstep)
                rec["be"] = True
                self.event(st, f"{cfg.break_even_r:g}R reached — stop moved to break-even {_fmt(new, pstep)}", "trade", sym)
            except Exception as exc:
                rec["be"] = True        # try once; never loop on an error
                self.event(st, f"Couldn't move the stop to break-even: {exc}", "warn", sym)

    def _trail(self, st: dict, cfg: CryptoConfig, ex, held: list[dict], now: float) -> None:
        """Trailing stop-loss: the exchange-side stop follows the best price since entry, trail_mult × the starting stop
        distance behind it, and only ever tightens. Checked every 30 s on 1-minute candles."""
        for pos in held:
            sym = str(pos["symbol"]).upper()
            rec = (st.get("stops") or {}).get(sym)
            if not rec or str(rec.get("side")) != str(pos.get("order_type")) or rec.get("trail_err"):
                continue
            try:
                entry = float(pos.get("entry_price") or 0)
                gap = cfg.trail_mult * abs(entry - float(rec["initial"]))
                if entry <= 0 or gap <= 0:
                    continue
                c = self.fetch(sym, "1m", 60, int(now) - 300, int(now))
                long = rec["side"] == "LONG"
                seen = float(c["high"].max() if long else c["low"].min())
                best = max(float(rec.get("best") or entry), seen) if long else min(float(rec.get("best") or entry), seen)
                rec["best"] = best
                pstep = float(ex.asset(sym).get("price_step") or 0.01)
                new = risk.trailing_stop(rec["side"], best, gap, risk.stop_price(pos), pstep)
                if new is None:
                    continue
                ex.move_stop(pos, new, pstep)
                rec["price"] = new
                self.event(st, f"Trailing stop moved to {_fmt(new, pstep)} (best {best:,} since entry)", "trade", sym)
            except Exception as exc:
                rec["trail_err"] = True     # stop trying for this position; the stop that is there stays
                self.event(st, f"Couldn't move the trailing stop: {exc} — the current stop stays", "warn", sym)
                self.notify(f"Crypto: trailing stop failed {sym}", f"{exc}. The current stop-loss stays in place.")

    def _breaker(self, st: dict, cfg: CryptoConfig, ex, held: list[dict], now: float) -> None:
        """Daily circuit breaker: realised + unrealised loss ≥ max_daily_loss_pct of the day's starting equity →
        close every position the bot trades and lock new entries until the next UTC day."""
        d = st["day"]
        if cfg.max_daily_loss_pct <= 0 or st.get("locked") or now - float(d.get("checked", 0)) < 60:
            return
        d["checked"] = now
        fx = cfg.usdt_inr if cfg.trade_currency == "INR" else 1.0
        try:
            if "start_equity" not in d:      # balance + the margin already locked in positions
                locked = sum(float(p.get("entry_price") or 0) * float(p.get("quantity") or 0) / max(1, float(p.get("leverage") or 1)) * fx
                             for p in held)
                d["start_equity"] = float(ex.balance()) + locked
            prices = {}
            for p in held:
                sym = str(p["symbol"]).upper()
                prices[sym] = float(self.fetch(sym, "1m", 60, int(now) - 300, int(now))["close"].iloc[-1])
            unreal = risk.open_pnl_inr(held, prices, fx)
            real = risk.realised_today(ex.closed_rows(), d["date"])
        except Exception as exc:
            log.warning("[CRYPTO] breaker could not evaluate: %s", exc)
            return
        d["pnl"] = round(real + unreal, 2)
        if not risk.day_loss_breached(d["start_equity"], real, unreal, cfg.max_daily_loss_pct):
            return
        reason = (f"Daily loss limit reached: ₹{real + unreal:,.0f} today (limit {cfg.max_daily_loss_pct:g}% of "
                  f"₹{d['start_equity']:,.0f})")
        st["locked"] = {"reason": reason, "at": _iso(now), "day": d["date"]}
        self.event(st, f"KILL-SWITCH: {reason} — closing every position and locking new entries until tomorrow (UTC)", "error")
        for pos in held:
            try:
                res = ex.close_position(pos, prices.get(str(pos["symbol"]).upper()), "Daily loss limit")
                self.event(st, f"Closed {pos.get('order_type')} (daily loss limit)", "trade", pos["symbol"], res)
            except Exception as exc:
                self.event(st, f"Couldn't close: {exc}", "error", pos.get("symbol"))
        self.notify("Crypto: kill-switch", reason)

    # ---------------------------------------------------------------- timing
    @staticmethod
    def last_closed_open(now: float, bar: int) -> float:
        """Open time of the last candle that has closed."""
        return math.floor(now / bar) * bar - bar

    @staticmethod
    def next_wake(now: float, bar: int) -> float:
        """2 seconds after the next candle close (UTC)."""
        return (math.floor(now / bar) + 1) * bar + CANDLE_CLOSE_DELAY_S

    def due(self, st: dict, now: float | None = None) -> bool:
        if not st.get("running"):
            return False
        now = time.time() if now is None else now
        cfg = CryptoConfig.from_dict(st.get("config"))
        boundary = math.floor(now / cfg.bar_seconds) * cfg.bar_seconds
        if now - boundary < CANDLE_CLOSE_DELAY_S:
            return False
        want = _iso(self.last_closed_open(now, cfg.bar_seconds))
        done = st.get("last_candle", {})
        return any(done.get(s) != want for s in cfg.symbols)

    # ---------------------------------------------------------------- exchange
    def exchange(self, st: dict, cfg: CryptoConfig):
        if self._exchange is not None:
            return self._exchange
        secret, _ = api_secret(self.store.repos)
        if not cfg.dry_run:
            if not secret:
                raise RuntimeError("Mudrex is not connected — connect it (Rules & settings) or set MUDREX_API_SECRET")
            return LiveExchange(secret, cfg.trade_currency)
        reader = None
        if secret:
            try:
                reader = LiveExchange(secret, cfg.trade_currency)
            except Exception as exc:
                log.warning("[DRY RUN] can't read the account (%s)", exc)
        return DryRunExchange(st.setdefault("paper", {}), cfg, reader)

    # ---------------------------------------------------------------- one pass
    def _window(self, cfg: CryptoConfig, now: float) -> tuple[int, int]:
        from .backtester import warmup_bars

        return int(now) - cfg.bar_seconds * (warmup_bars(cfg) + 5), int(now)

    def _prefetch(self, now: float) -> None:
        """Fetch every due coin's candles in parallel, outside the state lock (100 coins stay quick)."""
        from concurrent.futures import ThreadPoolExecutor

        st = self.store.load()
        if not st.get("running"):
            return
        try:
            cfg = CryptoConfig.from_dict(st.get("config"))
        except ValueError:
            return
        want = _iso(self.last_closed_open(now, cfg.bar_seconds))
        due = [s for s in cfg.symbols if (st.get("last_candle") or {}).get(s) != want]
        if len(due) < 2:
            return
        start, end = self._window(cfg, now)

        def one(sym):
            try:
                return sym, self.fetch(sym, cfg.aggregation, cfg.bar_seconds, start, end)
            except Exception:
                return sym, None      # fetched again (and the error logged) inside the tick
        with ThreadPoolExecutor(max_workers=6) as pool:
            self._pre = {s: df for s, df in pool.map(one, due) if df is not None}

    def tick(self, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        self._prefetch(now)

        def run(st: dict) -> None:
            if not st.get("running"):
                return
            cfg = CryptoConfig.from_dict(st.get("config"))
            st["last_tick"] = _iso(now)
            try:
                ex = self.exchange(st, cfg)
            except Exception as exc:
                self.event(st, f"Can't reach the account: {exc}", "error")
                return
            want = _iso(self.last_closed_open(now, cfg.bar_seconds))
            for sym in cfg.symbols:
                if st.setdefault("last_candle", {}).get(sym) == want:
                    continue
                try:
                    self.symbol(st, cfg, ex, sym, now)
                except Exception as exc:     # one symbol's failure never stops the others
                    self.event(st, f"Error: {exc.__class__.__name__}: {exc}", "error", sym)
            st["next_tick"] = _iso(self.next_wake(now, cfg.bar_seconds))

        return self.store.update(run)

    def symbol(self, st: dict, cfg: CryptoConfig, ex, sym: str, now: float) -> None:
        bar = cfg.bar_seconds
        start, end = self._window(cfg, now)
        raw = self._pre.pop(sym, None)
        df = closed_only(raw if raw is not None else self.fetch(sym, cfg.aggregation, bar, start, end), bar, now)
        if len(df) < cfg.ema_trend + 2:
            self.event(st, f"Only {len(df)} closed candles — need {cfg.ema_trend + 2} for the 200 EMA", "warn", sym)
            return
        d = add_indicators(df, cfg)
        sig = latest_signal(d)
        candle = sig["candle_time"]
        st.setdefault("signals", {})[sym] = sig

        stopped = ex.check_stops(sym, df, cfg)          # dry run only: virtual stop-loss
        if stopped:
            self.event(st, f"DRY RUN stop-loss hit — P&L ₹{stopped.get('pnl', 0):,.2f}", "trade", sym)

        pos = ex.position(sym)                          # existing position first: never a duplicate order
        side = pos.get("order_type") if pos else None
        if not pos:
            (st.get("stops") or {}).pop(sym, None)      # no position → no stop record to restore
        from .strategies import flip_name

        fl = flip_name(cfg.strategy)
        what = (f"bullish {fl}" if sig["cross_up"] else f"bearish {fl}" if sig["cross_down"] else f"no {fl}")
        quiet = not (sig["entry"] or sig["cross_up"] or sig["cross_down"] or pos)
        if not (quiet and len(cfg.symbols) > 10):   # many coins: log only crossovers / open positions
            self.event(st, f"Candle {pd.Timestamp(candle).tz_convert(IST):%H:%M} IST closed {sig['close']:,} · {what} · trend {sig['trend']} "
                       f"(EMA200 {sig['ema_trend']:,.2f}) · position {side or 'none'}"
                       + (f" → {sig['entry']} signal" if sig["entry"] else ""), "signal" if sig["entry"] or sig["cross_up"] or sig["cross_down"] else "info", sym,
                   {k: sig[k] for k in ("ema_fast", "ema_slow", "ema_trend", "atr")})

        if pos and ((side == "LONG" and sig["cross_down"]) or (side == "SHORT" and sig["cross_up"])):
            res = ex.close_position(pos, sig["close"], "Opposite signal")
            self.event(st, f"{'DRY RUN ' if cfg.dry_run else ''}Closed {side} on the opposite signal ({fl})", "trade", sym, res)
            self.notify(f"Crypto: closed {side} {sym}", f"Opposite {fl} at {sig['close']:,}")
            if not ex.wait_closed(sym):
                self.event(st, "Close sent but the position still shows open — no new entry this candle", "warn", sym)
                st["last_candle"][sym] = candle
                return
            pos, side = None, None

        if sig["entry"] and pos is None:
            reject = self.entry_blocked(st, cfg, ex, sym, df, now)
            held = [p for p in ex.positions() if str(p.get("symbol", "")).upper() in cfg.symbols]
            if reject:
                self.event(st, f"{sig['entry']} signal rejected: {reject}", "warn", sym)
                self.decide(sym, "REJECTED", reject, signal=sig["entry"])
            elif len(held) >= cfg.max_open_positions:
                why = f"already {len(held)} open position(s) — the max is {cfg.max_open_positions}"
                self.event(st, f"{sig['entry']} signal skipped: {why}", "info", sym)
                self.decide(sym, "SKIPPED", why, signal=sig["entry"])
            else:
                self.open(st, cfg, ex, sym, sig)
        elif sig["entry"] and side:
            self.event(st, f"{sig['entry']} signal but already {side} — no duplicate order", "info", sym)
            self.decide(sym, "SKIPPED", f"already {side}", signal=sig["entry"])
        else:
            self.decide(sym, "SKIPPED", f"{what}, trend {sig['trend']}, position {side or 'none'}")
        st["last_candle"][sym] = candle

    def entry_blocked(self, st: dict, cfg: CryptoConfig, ex, sym: str, df: pd.DataFrame, now: float) -> str:
        """Why a new entry must not happen right now ('' = fine): kill-switch lock, loss cooldown, thin volume."""
        if st.get("locked"):
            return st["locked"].get("reason") or "kill-switch is on"
        try:
            cool = risk.cooldown_active(ex.closed_rows(), sym, now, cfg.bar_seconds, cfg.cooldown_losses, cfg.cooldown_candles)
        except Exception as exc:                       # history is best-effort: never block on it
            log.warning("[CRYPTO] cooldown check skipped for %s: %s", sym, exc)
            cool = ""
        if cool:
            return cool
        ok, why = risk.liquidity_ok([float(v) for v in df["volume"].tolist()], cfg.min_volume_ratio)
        return "" if ok else f"thin volume — {why}"

    def open(self, st: dict, cfg: CryptoConfig, ex, sym: str, sig: dict) -> None:
        side, price, atr = sig["entry"], float(sig["close"]), float(sig["atr"])
        a = ex.asset(sym)
        num = lambda k, d=0.0: float(a.get(k) or d)  # noqa: E731
        qstep, pstep = num("quantity_step", 0.001), num("price_step", 0.01)

        # isolated margin + leverage, never above the .env cap or the asset's own maximum
        lev = int(min(cfg.leverage, MAX_LEVERAGE, num("max_leverage", cfg.leverage) or cfg.leverage))
        cur = ex.leverage(sym)
        if not cur or int(float(cur.get("leverage") or 0)) != lev or cur.get("margin_type", "ISOLATED") != "ISOLATED":
            res = ex.set_leverage(sym, lev, "ISOLATED")
            self.event(st, f"Leverage set to {lev}x ISOLATED", "info", sym, res)
            cur = ex.leverage(sym)
            if not cur or int(float(cur.get("leverage") or 0)) != lev or cur.get("margin_type") != "ISOLATED":
                self.event(st, f"Leverage / margin not confirmed as {lev}x ISOLATED ({cur}) — not opening", "error", sym)
                return

        # size: risk % of the balance on the stop distance, capped by the margin limit
        balance = ex.balance()
        fx = cfg.usdt_inr if cfg.trade_currency == "INR" else 1.0
        stop_dist = cfg.stop_distance(price, atr)
        qty_risk = (balance * cfg.risk_per_trade_pct / 100) / fx / stop_dist
        margin = min(cfg.max_margin_inr if cfg.trade_currency == "INR" else cfg.max_margin_inr / cfg.usdt_inr, balance * 0.95)
        qty_cap = margin / fx * lev / price
        qty = _floor_step(min(qty_risk, qty_cap, num("max_contract", 1e12)), qstep)
        if qty <= 0 or qty < num("min_contract") or qty * price < num("min_notional_value"):
            self.event(st, f"{side} signal skipped: size {qty:g} is below the minimum (balance ₹{balance:,.0f}, "
                           f"min {a.get('min_contract')} / {a.get('min_notional_value')} USDT)", "warn", sym)
            return
        sl = _floor_step(price - stop_dist, pstep) if side == "LONG" else _ceil_step(price + stop_dist, pstep)
        candle_ts = int(pd.Timestamp(sig["candle_time"]).timestamp())
        payload = {
            "quantity": _fmt(qty, qstep), "order_type": side, "trigger_type": "MARKET",
            "is_stoploss": True, "stoploss_price": _fmt(sl, pstep),
            "client_order_id": f"e921-{sym}-{candle_ts}-{side[0]}"[:64],
        }
        self.event(st, f"{'DRY RUN — would place' if cfg.dry_run else 'Placing'} {side} {payload['quantity']} @ market, "
                       f"stop-loss {payload['stoploss_price']} (stop {stop_dist / price * 100:.2f}% away), {lev}x isolated, "
                       f"margin ≈ ₹{qty * price * fx / lev:,.0f}", "trade", sym,
                   {**payload, "trade_currency": cfg.trade_currency, "symbol": sym})
        res = ex.place_order(sym, {**payload, "_price": price, "_candle_time": sig["candle_time"]} if cfg.dry_run else payload)
        self.event(st, f"{'DRY RUN ' if cfg.dry_run else ''}{side} opened", "trade", sym, res)
        st.setdefault("stops", {})[sym] = {"side": side, "price": float(payload["stoploss_price"]), "initial": float(payload["stoploss_price"]),
                                           "qty": payload["quantity"], "opened": _iso(time.time())}
        self.decide(sym, "EXECUTED", f"{side} {payload['quantity']} @ {price}", stop=payload["stoploss_price"], client_order_id=payload["client_order_id"])
        self.notify(f"Crypto: {side} {sym}{' (dry run)' if cfg.dry_run else ''}",
                    f"{payload['quantity']} at ~{price:,} · stop {payload['stoploss_price']}")

    # ---------------------------------------------------------------- stop
    def stop(self, close_all: bool = False) -> dict:
        def run(st: dict) -> None:
            st["running"] = False
            st["stopped_at"] = utc_now().isoformat(timespec="seconds")
            self.event(st, "Bot stopped" + (" — closing every open position" if close_all else ""), "warn")
            if not close_all:
                return
            cfg = CryptoConfig.from_dict(st.get("config"))
            ex = self.exchange(st, cfg)
            for pos in ex.positions():
                if pos.get("symbol") not in cfg.symbols:
                    continue      # never touch positions the bot doesn't trade
                try:
                    price = None
                    if cfg.dry_run:
                        now = time.time()
                        df = self.fetch(pos["symbol"], cfg.aggregation, cfg.bar_seconds, int(now) - cfg.bar_seconds * 3, int(now))
                        price = float(df["close"].iloc[-1])
                    res = ex.close_position(pos, price, "Stopped by you")
                    self.event(st, f"Closed {pos.get('order_type')} (stop & close all)", "trade", pos["symbol"], res)
                except Exception as exc:
                    self.event(st, f"Couldn't close: {exc}", "error", pos.get("symbol"))

        return self.store.update(run)


# ─────────────────────────────────────────────────────────────── the stand-alone loop
def heartbeat(store: StateStore, who: str) -> bool:
    """Claim the runner slot; False if another live runner (the app or another process) holds it."""
    ok = True

    def run(st: dict) -> None:
        nonlocal ok
        r = st.get("runner") or {}
        if r.get("id") not in (None, who) and time.time() - float(r.get("beat", 0)) < HEARTBEAT_STALE_S:
            ok = False
            return
        st["runner"] = {"id": who, "beat": time.time()}

    store.update(run)
    return ok


def main() -> None:
    ap = argparse.ArgumentParser(description="24/7 Mudrex crypto futures bot (9/21 EMA + 200 EMA)")
    ap.add_argument("--once", action="store_true", help="one pass now, then exit")
    a = ap.parse_args()
    store, bot = StateStore(), CryptoBot()
    who = f"cli:{socket.gethostname()}:{os.getpid()}"
    st = store.load()
    if not st.get("running"):
        cfg = CryptoConfig.from_dict(st.get("config"))   # the app's saved settings, else config.py

        def start(s: dict) -> None:
            s.update(running=True, mode="dry_run" if cfg.dry_run else "live", config=cfg.to_dict(),
                     started_at=utc_now().isoformat(timespec="seconds"))
            bot.event(s, f"Bot started from the command line ({'DRY RUN' if cfg.dry_run else 'LIVE'})", "warn")

        store.update(start)
    log.info("Crypto bot running — Ctrl+C to stop (positions stay open)")
    while True:
        if not heartbeat(store, who):
            log.error("Another runner (the app?) is already running this bot — exiting")
            return
        st = store.load()
        if not st.get("running"):
            log.info("Bot was stopped — exiting")
            return
        if bot.due(st) or a.once:
            bot.tick()
        if a.once:
            return
        cfg = CryptoConfig.from_dict(st.get("config"))
        wake = bot.next_wake(time.time(), cfg.bar_seconds)
        # sleep in short steps so a Stop from the app and the heartbeat are seen
        while time.time() < wake:
            time.sleep(min(30.0, max(0.0, wake - time.time())))
            if not heartbeat(store, who) or not store.load().get("running"):
                break


if __name__ == "__main__":
    main()
