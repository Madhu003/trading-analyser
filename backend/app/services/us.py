"""
US stocks (Upstox US orders, Yahoo prices): status, preview + confirm + start / stop, read-only scan and backtest for the four
systems. PAPER is the default; a live start needs the app in LIVE mode, `live: true` in the previewed setup, a capital cap,
an Upstox login and a US-activated account. The systems run in a background thread of this process (US_BOT=off disables it).
"""
from __future__ import annotations

import logging
import math
import os
import re
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Lock
from typing import Any

import pandas as pd

from crypto.bot import heartbeat
from screener.constants import LOGGER_NAME, ORDER_MODE_LIVE
from screener.orders import ConfirmationTokens, OrderError
from screener.paper import TradingMode
from screener.repositories import Repositories
from us import data as us_data
from us import strategies as S
from us.backtest import _cagr, _dd
from us.backtest import backtest as run_backtest
from us.broker import UsApiError, fee_estimate
from us.engine import (DEFAULT_LIMITS, ET, DataUnreliable, UsEngine, UsStateStore, blank, funds_value, make_broker, now_iso)
from us.paper import UsPaperAccount
from us.universe import DEFAULT_STOCKS

from ..config import AppConfig
from ..errors import NotFound, Unprocessable, UpstreamError

log = logging.getLogger(LOGGER_NAME)

KIND_US = "us_start"
SYSTEM_IDS = list(S.US_SYSTEMS)
LIVE_DEFAULT_CAPITAL, LIVE_MAX_CAPITAL, PAPER_DEFAULT_CAPITAL = 1000.0, 5000.0, 2500.0
ACCOUNT_TTL = 5                       # seconds a live funds / holdings read is reused (real-time numbers: never longer)
_account_cache: dict[int, tuple[float, dict]] = {}
_backtest_cache: dict[tuple, tuple[float, dict]] = {}
_backtests_seen: dict[str, float] = {}
_SYM = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}$")


def max_live_capital(settings=None) -> float:
    """Hard ceiling for one system's live capital: 5000 USD unless US_MAX_CAPITAL_USD (or settings.us_max_capital_usd) says more."""
    for v in (os.getenv("US_MAX_CAPITAL_USD"), getattr(settings, "us_max_capital_usd", None)):
        try:
            if v and float(v) > 0:
                return float(v)
        except (TypeError, ValueError):
            pass
    return LIVE_MAX_CAPITAL


SERVICE_KEYS = ("capital_usd", "limits")      # kept with the system's state, not part of the strategy's own settings


def _strategy_part(cfg):
    """The strategy's own settings: the capital and limits the dashboard form puts in the same object are taken out."""
    return {k: v for k, v in cfg.items() if k not in SERVICE_KEYS} if isinstance(cfg, dict) else cfg


def _num(v: Any, name: str, lo: float, hi: float) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float, str)):
        raise Unprocessable(f"{name} must be a number")
    try:
        x = float(v)
    except ValueError:
        raise Unprocessable(f"{name} must be a number") from None
    if not math.isfinite(x) or not lo <= x <= hi:
        raise Unprocessable(f"{name} must be between {lo:g} and {hi:g}")
    return x


class UsService:
    def __init__(self, repos: Repositories, settings, broker_factory=None, data=us_data, clock=None):
        self.repos, self.settings, self.data = repos, settings, data
        self.broker_factory = broker_factory or (lambda: make_broker(settings))
        self.engine = UsEngine(repos, settings, self.broker_factory, data, clock=clock)

    # ---------------------------------------------------------------- helpers
    def _check_id(self, sid: str) -> str:
        if sid not in S.US_SYSTEMS:
            raise NotFound(f"Unknown US system {sid!r}")
        return sid

    def _broker(self):
        try:
            return self.broker_factory()
        except Exception:
            return None

    def _account(self, broker) -> dict:
        """Live funds + holdings, reused for ACCOUNT_TTL seconds. activated: True / False (UDAPI1316) / None (unknown)."""
        hit = _account_cache.get(id(broker))
        if hit and time.time() - hit[0] < ACCOUNT_TTL:
            return hit[1]
        out: dict[str, Any] = {"activated": None, "funds": None, "holdings": None, "error": None}
        try:
            out["funds"] = broker.funds()
            out["activated"] = True
            try:
                out["holdings"] = [self._holding(h) for h in broker.holdings()]
            except Exception as exc:
                out["error"] = f"holdings: {str(exc)[:120]}"
        except UsApiError as exc:
            out["activated"] = False if exc.code == "UDAPI1316" else None
            out["error"] = str(exc)[:200]
        except Exception as exc:
            out["error"] = f"{exc.__class__.__name__}: {str(exc)[:120]}"
        _account_cache.clear()
        _account_cache[id(broker)] = (time.time(), out)
        return out

    @staticmethod
    def _holding(h: dict) -> dict:
        def f(*names):
            for n in names:
                try:
                    return float(h[n])
                except (KeyError, TypeError, ValueError):
                    pass
            return None
        qty, avg, last = f("quantity", "available_quantity"), f("average_price", "avg_price"), f("last_price", "ltp")
        return {"symbol": str(h.get("trading_symbol") or h.get("symbol") or "").upper(), "qty": qty, "avg": avg, "last": last,
                "value": round(qty * last, 2) if qty is not None and last is not None else None,
                "pnl": round((last - avg) * qty, 2) if None not in (qty, avg, last) else None}

    def _prices(self, symbols) -> dict[str, float | None]:
        """Live quotes (data.quote caches ~15 s). A symbol with no quote is None: it is never shown from memory."""
        syms = sorted(set(symbols))

        def one(s):
            try:
                return s, float(self.data.quote(s))
            except Exception:
                return s, None
        if not syms:
            return {}
        with ThreadPoolExecutor(max_workers=6) as pool:
            return dict(pool.map(one, syms))

    def limits_for(self, raw: Any) -> dict:
        raw = raw or {}
        if not isinstance(raw, dict) or set(raw) - set(DEFAULT_LIMITS):
            raise Unprocessable(f"limits: only {sorted(DEFAULT_LIMITS)} are allowed")
        pct = _num(raw.get("max_daily_loss_pct", DEFAULT_LIMITS["max_daily_loss_pct"]), "max_daily_loss_pct", 0.1, 10)
        n = int(_num(raw.get("max_orders_per_day", DEFAULT_LIMITS["max_orders_per_day"]), "max_orders_per_day", 1, 100))
        return {"max_daily_loss_pct": pct, "max_orders_per_day": n}

    # ---------------------------------------------------------------- status / detail
    def _system(self, sid: str, st: dict, prices: dict) -> dict:
        meta = S.US_SYSTEMS[sid]
        cfg = st.get("config") or meta["defaults"]
        pos = st["positions"]
        vals = [(p, prices.get(s)) for s, p in pos.items()]
        known = all(px is not None for _, px in vals)
        return {"id": sid, "label": meta["label"], "about": meta["about"], "kind": meta["kind"], "defaults": meta["defaults"],
                "config": cfg, "running": bool(st.get("running")), "mode": st.get("mode") if st.get("running") else None,
                "started_at": st.get("started_at"), "last_run": st.get("last_run"), "next_run": st.get("next_run") if st.get("running") else None,
                "capital_usd": st.get("capital_usd") or None, "limits": {**DEFAULT_LIMITS, **(st.get("limits") or {})},
                "summary": {"positions": len(pos),
                            "value_usd": round(sum(p["qty"] * px for p, px in vals), 2) if known else None,
                            "pnl_usd": round(sum((px - p["entry"]) * p["qty"] for p, px in vals), 2) if known else None,
                            "realized_usd": round(float((st.get("pnl") or {}).get("realized", 0)), 2)}}

    def _market(self, broker) -> dict:
        now = self.engine.now()
        holiday = self.engine.holiday(now.date(), broker)
        m = now.hour * 60 + now.minute
        is_open = now.weekday() < 5 and holiday is not True and (holiday is not None or broker is None) and 570 <= m < 960
        return {"open": bool(is_open), "holiday": holiday, "checked_at": datetime.now(ET).isoformat(timespec="seconds")}

    def status(self) -> dict[str, Any]:
        broker = self._broker()
        states = {sid: UsStateStore(self.repos, sid).load() for sid in SYSTEM_IDS}
        paper = UsPaperAccount(self.repos).state()
        prices = self._prices([s for st in states.values() for s in st["positions"]] + list(paper["holdings"]))
        acct = self._account(broker) if broker else {"activated": None, "funds": None, "holdings": None}
        holdings = []
        tot = paper["cash"]
        for sym, h in paper["holdings"].items():
            last = prices.get(sym)
            holdings.append({"symbol": sym, "qty": h["qty"], "avg": round(h["avg"], 4), "last": last,
                             "value": round(h["qty"] * last, 2) if last else None,
                             "pnl": round((last - h["avg"]) * h["qty"], 2) if last else None})
            tot += h["qty"] * (last or h["avg"])
        return {"app_mode": TradingMode.get(self.repos),
                "connection": {"upstox": broker is not None, "us_activated": acct["activated"], "data": self.data.data_health()},
                "market": self._market(broker),
                "systems": [self._system(sid, st, prices) for sid, st in states.items()],
                "paper": {"cash": round(paper["cash"], 2), "start_cash": paper.get("start_cash"), "equity": round(tot, 2),
                          "prices_ok": all(h["last"] for h in holdings), "holdings": holdings},
                "live": {"funds": acct["funds"], "holdings": acct["holdings"]}}

    def detail(self, sid: str) -> dict[str, Any]:
        self._check_id(sid)
        st = UsStateStore(self.repos, sid).load()
        prices = self._prices(st["positions"])
        positions = []
        for s, p in st["positions"].items():
            last = prices.get(s)
            positions.append({"symbol": s, "qty": p["qty"], "entry": round(p["entry"], 4), "last": last,
                              "pnl": round((last - p["entry"]) * p["qty"], 2) if last else None, "opened_at": p.get("opened_at"),
                              "stop": p.get("stop"), "target": p.get("target"), "mode": p.get("mode")})
        orders = [{k: o.get(k) for k in ("time", "symbol", "side", "qty", "price", "status", "mode")} for o in st["orders"]]
        return {"system": self._system(sid, st, prices), "events": st["events"][:150], "positions": positions, "orders": orders,
                "watch": st.get("watch") or [], "last_decision": st.get("last_decision"), "closed": st["closed"][:50]}

    # ---------------------------------------------------------------- scan (read-only)
    def scan(self, sid: str) -> dict[str, Any]:
        self._check_id(sid)
        st = UsStateStore(self.repos, sid).load()
        if not st.get("capital_usd"):
            st["capital_usd"] = LIVE_DEFAULT_CAPITAL if TradingMode.get(self.repos) == ORDER_MODE_LIVE else PAPER_DEFAULT_CAPITAL
        try:
            dec = self.engine.decide(sid, st, self.engine.now())
        except DataUnreliable as exc:
            raise UpstreamError(f"Price data unreliable, nothing decided: {exc}")
        except ValueError as exc:
            raise Unprocessable(str(exc))
        return {k: dec.get(k) for k in ("as_of", "buys", "sells", "watch", "skipped", "data_failed")}

    # ---------------------------------------------------------------- preview / start / stop
    def preview(self, sid: str, raw: dict[str, Any]) -> dict[str, Any]:
        """Check a setup and issue a one-time confirm token. Nothing starts here."""
        self._check_id(sid)
        raw = dict(raw or {})
        conf = _strategy_part(raw.get("config"))
        if raw.get("capital_usd") in (None, "") and isinstance(raw.get("config"), dict):
            raw["capital_usd"] = raw["config"].get("capital_usd")        # the form sends it inside the config
        try:
            cfg = S.make_config(sid, conf)
        except (ValueError, TypeError) as exc:
            raise Unprocessable(str(exc))
        want_live = raw.get("live") is True
        app_mode = TradingMode.get(self.repos)
        limits = self.limits_for(raw.get("limits"))
        checks: list[dict] = []

        def check(name: str, ok: bool, blocking: bool, detail: str) -> None:
            checks.append({"check": name, "ok": bool(ok), "blocking": blocking, "detail": detail})

        mode = "live" if want_live else "paper"
        paper = UsPaperAccount(self.repos).state()
        ceiling = max_live_capital(self.settings) if want_live else paper["cash"]
        default_cap = LIVE_DEFAULT_CAPITAL if want_live else min(PAPER_DEFAULT_CAPITAL, paper["cash"])
        cap = raw.get("capital_usd")
        cap = default_cap if cap is None else _num(cap, "capital_usd", 1, 1e9)
        st = UsStateStore(self.repos, sid).load()
        check("Not already running", not st.get("running"), True,
              "stopped" if not st.get("running") else "already running: stop it first")
        if st["positions"] and st.get("mode") and st["mode"] != mode:
            check("No open positions in the other mode", False, True,
                  f"it still holds {st['mode']} positions: stop with 'close all' first")
        check("Mode", True, False, "PAPER (virtual money): the default" if not want_live else "LIVE: real money on Upstox US")
        if want_live:
            check("App is in LIVE mode", app_mode == ORDER_MODE_LIVE, True,
                  f"the app is in {app_mode.upper()} mode" + ("" if app_mode == ORDER_MODE_LIVE else ": switch it to LIVE first"))
        check("Capital cap", 1 <= cap <= ceiling, True,
              f"${cap:,.2f} for this system (limit ${ceiling:,.2f}" + (", hard max; change US_MAX_CAPITAL_USD to raise" if want_live else ", the paper cash") + ")")
        broker = self._broker()
        check("Upstox connected", broker is not None, want_live,
              "logged in" if broker else "not connected" + (": live needs Upstox" if want_live else " (paper works without it)"))
        acct = self._account(broker) if broker else {"activated": None, "funds": None}
        check("US account activated", acct["activated"] is True or (not want_live and acct["activated"] is None), want_live,
              {True: "Upstox reports US trading is active", False: "UDAPI1316: US trading is not activated on this Upstox account",
               None: "could not be confirmed" + (f" ({acct.get('error')})" if acct.get("error") else "")}[acct["activated"]])
        try:
            spy = self.data.fetch_daily("SPY", 1)
            check("Price data (Yahoo)", True, True, f"SPY last bar {pd.Timestamp(spy['Time'].iloc[-1]).date()}, close {float(spy['Close'].iloc[-1]):,.2f}")
        except Exception as exc:
            check("Price data (Yahoo)", False, True, f"SPY unavailable: {str(exc)[:150]}")
        mk = self._market(broker)
        check("Market", True, False, ("open now" if mk["open"] else "closed now" + (" (holiday)" if mk["holiday"] else ""))
              + ": daily systems decide 20 min after the close; paper orders fill at the next open")
        if want_live:
            funds = funds_value(acct["funds"])
            others = sum(float(o.get("capital_usd") or 0) for oid in SYSTEM_IDS if oid != sid
                         for o in [UsStateStore(self.repos, oid).load()] if o.get("running") and o.get("mode") == "live")
            check("Funds cover the capital", funds is not None and cap <= funds, True,
                  f"${funds:,.2f} available" if funds is not None else "available funds could not be read")
            check("All live systems' caps fit the funds", funds is not None and others + cap <= funds, True,
                  f"running live systems ${others:,.2f} + this ${cap:,.2f} = ${others + cap:,.2f}"
                  + (f" vs ${funds:,.2f}" if funds is not None else ""))
        else:
            others = sum(float(o.get("capital_usd") or 0) for oid in SYSTEM_IDS if oid != sid
                         for o in [UsStateStore(self.repos, oid).load()] if o.get("running") and o.get("mode") == "paper")
            check("Paper cash covers all paper systems", others + cap <= paper["cash"] + 1e-6, False,
                  f"paper systems ${others + cap:,.2f} vs paper cash ${paper['cash']:,.2f}")
        typical = self._typical_order(sid, cfg, cap)
        fee = fee_estimate(typical)["fee"]
        min_usd = getattr(cfg, "min_order_usd", 0) or 0
        note = f"typical order ~${typical:,.0f}: fee ~${fee:.2f} ({fee / typical * 100:.2f}%)" if typical > 0 else "no order size"
        if typical < min_usd:
            note += f"; below ${min_usd:,.0f} (min_order_usd) the system skips such orders: raise capital or lower min_order_usd"
        elif typical < 1000:
            note += "; under ~$1,000 the $1 minimum fee exceeds 0.1%: consider more capital or fewer positions"
        check("Order size vs the $1 minimum fee", typical >= 1000 and typical >= min_usd, False, note)
        seen = time.time() - _backtests_seen.get(sid, 0) < 86400
        check("Backtest", seen, False, "backtested in this session" if seen else "no backtest run yet: test the rules before real money")
        blocked = [c["check"] for c in checks if c["blocking"] and not c["ok"]]
        plan = {"system": sid, "config": cfg.public(), "live": want_live, "capital_usd": round(cap, 2), "limits": limits}
        steps = [("REAL money: orders go to your Upstox US account by themselves, without asking again" if want_live
                  else "PAPER: virtual money, nothing is sent to Upstox"),
                 f"{S.US_SYSTEMS[sid]['label']}: {S.US_SYSTEMS[sid]['about']}",
                 ("Decides once per US trading day, 20 min after the close, on final Yahoo prices; "
                  + ("places DAY limit orders (BUY +0.3%, SELL -0.3% from the close) that queue for the next open"
                     if want_live else "paper orders fill at the first quote after 09:35 ET next session") if S.US_SYSTEMS[sid]["kind"] != "intraday"
                  else "Trades 09:30-15:55 ET on 5-minute bars, one trade per stock per day, flat by 15:50 ET"),
                 f"Capital cap ${cap:,.2f}; stops for the day at a {limits['max_daily_loss_pct']:g}% loss; at most {limits['max_orders_per_day']} orders a day",
                 "Long only: it never shorts and never borrows; every order passes a server-side guard",
                 "You can stop it any time (optionally selling what it holds); stopping cancels its open orders"]
        pv = {"kind": KIND_US, "action": "US_START", "symbol": sid, "plan": plan, "mode": mode, "checks": checks,
              "blocked_by": blocked, "steps": steps}
        if not blocked:
            pv.update(confirm_token=ConfirmationTokens.issue(pv), expires_in=ConfirmationTokens.TTL)
        return {k: v for k, v in pv.items() if k not in ("kind", "action", "symbol")}

    @staticmethod
    def _typical_order(sid: str, cfg, cap: float) -> float:
        if sid == "us_52w":
            return min(cap / cfg.max_positions, cap * cfg.position_pct / 100)
        if sid == "us_dual":
            return cap / cfg.top_n
        return cap * cfg.position_pct / 100

    def start(self, token: str, expected: str | None = None) -> dict[str, Any]:
        try:
            pv = ConfirmationTokens.redeem(token or "", KIND_US)
        except OrderError as exc:
            raise Unprocessable(str(exc))
        plan = pv["plan"]
        sid = self._check_id(plan["system"])
        if expected is not None and expected != sid:
            raise Unprocessable("This confirmation is for a different system: preview again")
        cfg = S.make_config(sid, plan["config"])
        live, cap = plan["live"] is True, float(plan["capital_usd"])
        limits = self.limits_for(plan.get("limits"))
        if live:                                    # everything that must hold for real money is re-checked at the click
            if TradingMode.get(self.repos) != ORDER_MODE_LIVE:
                raise Unprocessable("The app is not in LIVE mode: switch it to LIVE and preview again")
            if not 1 <= cap <= max_live_capital(self.settings):
                raise Unprocessable("Capital cap is outside the allowed range: preview again")
            broker = self._broker()
            if broker is None:
                raise Unprocessable("Upstox is not connected")
            acct = self._account(broker)
            if acct["activated"] is not True:
                raise Unprocessable("US trading is not confirmed active on the Upstox account")
            funds = funds_value(acct["funds"])
            others = sum(float(o.get("capital_usd") or 0) for oid in SYSTEM_IDS if oid != sid
                         for o in [UsStateStore(self.repos, oid).load()] if o.get("running") and o.get("mode") == "live")
            if funds is None or others + cap > funds:
                raise Unprocessable("Funds do not cover the live capital caps of all running systems")
        mode = "live" if live else "paper"
        now = self.engine.now()

        def run(st: dict) -> None:
            if st.get("running"):
                raise Unprocessable(f"{sid} is already running")
            if (st["positions"] or st["pending"]) and st.get("mode") not in (None, mode):
                raise Unprocessable(f"It still holds {st['mode']} positions or orders: stop with close all first")
            if st.get("mode") not in (None, mode):
                st["pnl"] = blank()["pnl"]
            st.update(running=True, mode=mode, config=cfg.public(), capital_usd=cap, limits=limits, started_at=now_iso(), stopped_at=None,
                      next_run=self.engine.next_run(sid, now), halted_day=None)
            st["events"].insert(0, {"time": now_iso(), "level": "warn", "symbol": None,
                                    "message": f"Started ({'LIVE: real money' if live else 'PAPER'}), capital ${cap:,.2f}"})
        UsStateStore(self.repos, sid).update(run)
        log.warning("[US] %s started in %s mode, capital %.2f", sid, mode.upper(), cap)
        return self.detail(sid)

    def stop(self, sid: str, close_all: bool = False) -> dict[str, Any]:
        self._check_id(sid)
        try:
            self.engine.stop(sid, bool(close_all))
        except Exception as exc:
            raise Unprocessable(f"Stop failed: {exc}")
        _account_cache.clear()
        return self.detail(sid)

    # ---------------------------------------------------------------- backtest
    def backtest(self, raw: dict[str, Any]) -> dict[str, Any]:
        raw = raw or {}
        sid = self._check_id(str(raw.get("system") or ""))
        years = int(_num(raw.get("years", 3), "years", 1, 10))
        cash = _num(raw.get("start_cash", 10_000), "start_cash", 100, 1e8)
        cfg_raw = _strategy_part(dict(raw.get("config") or {}))
        syms = raw.get("symbols")
        if syms is not None:
            if not isinstance(syms, list) or not 1 <= len(syms) <= 100:
                raise Unprocessable("symbols must be a list of 1 to 100 tickers")
            syms = list(dict.fromkeys(str(s).strip().upper() for s in syms))
            if any(not _SYM.match(s) for s in syms):
                raise Unprocessable("symbols: bad ticker")
            if sid != "us_52w":
                cfg_raw["symbols"] = syms
        try:
            cfg = S.make_config(sid, cfg_raw)
        except (ValueError, TypeError) as exc:
            raise Unprocessable(str(exc))
        intraday = sid == "us_orb"
        universe = (syms or list(DEFAULT_STOCKS)) if sid == "us_52w" else list(cfg.symbols)
        extra = ["SPY"] + ([cfg.cash_symbol, cfg.cash_fallback] if sid == "us_dual" else [])
        key = (sid, str(cfg.public()), tuple(universe), years, cash, "i" if intraday else "d")
        hit = _backtest_cache.get(key)
        if hit and time.time() - hit[0] < 600:
            return hit[1]

        def one(s):
            try:
                if intraday:
                    return s, self.data.fetch_intraday(s, f"{cfg.bar_min}m", 7 if cfg.bar_min == 1 else 59), None
                return s, self.data.fetch_daily(s, min(10, years + 2)), None
            except Exception as exc:
                return s, None, str(exc)[:120]
        names = list(dict.fromkeys(universe + ([] if intraday else extra)))
        with ThreadPoolExecutor(max_workers=8) as pool:
            res = list(pool.map(one, names))
        frames = {s: df for s, df, _ in res if df is not None and len(df)}
        failed = {s: e or "no data" for s, df, e in res if df is None or not len(df)}
        miss = [s for s in universe if s not in frames]
        if not frames or len(miss) > 0.2 * len(universe):
            raise UpstreamError("Price data unavailable for " + ", ".join(f"{s} ({failed.get(s)})" for s in miss[:5]))
        if sid == "us_52w" and "SPY" in frames and "SPY" not in universe:
            spy = frames.pop("SPY")                  # a benchmark only: the system must not trade it
        else:
            spy = frames.get("SPY")
        start = None
        if not intraday:
            last = max(pd.Timestamp(f["Time"].iloc[-1]) for f in frames.values())
            start = last - pd.DateOffset(years=years)
        try:
            res_bt = run_backtest(sid, frames, cfg, cash, start=start)
        except ValueError as exc:
            raise Unprocessable(str(exc))
        eq = [{"t": e["time"], "v": e["equity"]} for e in res_bt["equity"]]
        if len(eq) > 400:
            step = len(eq) / 400
            eq = [eq[min(len(eq) - 1, int(i * step))] for i in range(400)][:-1] + [eq[-1]]
        m = res_bt["metrics"]
        if m.get("buy_hold") is None and spy is not None and eq:
            d = S.prep(spy)
            d = d[(d["Time"] >= pd.Timestamp(eq[0]["t"]).normalize()) & (d["Time"] <= pd.Timestamp(eq[-1]["t"]) + pd.Timedelta(days=1))]
            if len(d) > 1:
                c = d["Close"]
                m["buy_hold"] = {"symbol": "SPY", "return_pct": round((c.iloc[-1] / c.iloc[0] - 1) * 100, 2),
                                 "cagr_pct": _cagr(c.iloc[0], c.iloc[-1], d["Time"].iloc[0], d["Time"].iloc[-1]),
                                 "max_drawdown_pct": round(_dd(c), 2)}
        out = {"system": sid, "from": eq[0]["t"] if eq else None, "to": eq[-1]["t"] if eq else None, "symbols": sorted(universe),
               "trades": res_bt["trades"][-500:], "equity": eq, "metrics": m, "cfg": res_bt["cfg"],
               "notes": ([f"skipped (no data): {', '.join(miss)}"] if miss else [])
                        + (["intraday history is limited to the last ~2 months (Yahoo)"] if intraday else [])}
        _backtest_cache.clear()
        _backtest_cache[key] = (time.time(), out)
        _backtests_seen[sid] = time.time()
        return out


class UsScheduler:
    """Background thread: ticks every running US system every INTERVAL seconds (a heartbeat keeps two processes from both trading)."""

    INTERVAL = 30
    _started = False
    _lock = Lock()

    @classmethod
    def enabled(cls) -> bool:
        return os.getenv("US_BOT", "on").strip().lower() not in ("0", "off", "false", "no")

    @classmethod
    def start(cls, config: AppConfig) -> None:
        import threading

        from screener.settings import Settings

        if not cls.enabled():
            log.info("[US] runner off in this process (US_BOT=off)")
            return
        with cls._lock:
            if cls._started:
                return
            cls._started = True
        who = f"app:{socket.gethostname()}:{os.getpid()}"

        def notify(title: str, body: str) -> None:
            if not config.push_configured:
                return
            try:
                from .push import PushService

                PushService(Repositories.for_schema(None), config).send({"title": title, "body": body, "url": "/#/s/us"})
            except Exception as exc:
                log.info("[US] push failed: %s", exc)

        def loop():
            log.info("[US] runner on (ticks every %ss)", cls.INTERVAL)
            while True:
                try:
                    repos = Repositories.for_schema(None)
                    engine = UsEngine(repos, Settings.load(), None, us_data, notify=notify)
                    engine.broker_factory = lambda: make_broker(Settings.load())
                    for sid in SYSTEM_IDS:
                        try:
                            store = UsStateStore(repos, sid)
                            if store.load().get("running") and heartbeat(store, who):
                                engine.tick(sid)
                        except Exception:
                            log.exception("[US] %s tick failed", sid)
                except Exception:
                    log.exception("[US] loop failed")
                time.sleep(cls.INTERVAL)

        threading.Thread(target=loop, name="us-bot", daemon=True).start()


__all__ = ["UsService", "UsScheduler", "KIND_US"]
