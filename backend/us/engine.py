"""
US trading engine: runs one system per tick (the scheduler calls tick(system_id) every ~30 s for each running system).

Daily systems (us_52w, us_dual, us_rsi2) decide ONCE per US trading day, 20 minutes after the close, on final data; the orders
fill at the NEXT session: paper = at the first quote after 09:35 ET, live = DAY LIMIT orders placed right after the decision
(Upstox queues them as AMO, UNVERIFIED) and reconciled against the order book / holdings. Intraday us_orb trades 09:30-15:55 ET
and is flat by 15:50. Every order, paper or live, passes guard(). Live money is NEVER touched unless the state says mode=live.
"""
from __future__ import annotations

import json
import logging
import math
import re
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from . import data as us_data
from . import strategies as S
from .broker import MAX_ORDER, MIN_ORDER, UsApiError, UsBroker, fee_estimate
from .paper import UsPaperAccount
from .universe import DEFAULT_STOCKS

log = logging.getLogger("us.engine")

ET = ZoneInfo("America/New_York")
KEY = "us_bot:{}"
OPEN_MIN, CLOSE_MIN = 570, 960
DECIDE_MIN = 16 * 60 + 20          # close + 20 min: the day's bar is final
PAPER_FILL_MIN, LAST_FILL_MIN = 9 * 60 + 35, 15 * 60 + 55
MAX_EVENTS, MAX_ORDERS, MAX_CLOSED = 300, 200, 300
MAX_FAIL_FRAC = 0.2
DEFAULT_LIMITS = {"max_daily_loss_pct": 2.0, "max_orders_per_day": 20}
DONE = {"complete", "completed", "filled", "executed", "traded"}
DEAD = {"cancelled", "canceled", "rejected", "expired", "failed"}
OWNED = ("last_run", "next_run", "pending", "positions", "pnl", "orders", "watch", "last_decision", "last_decision_day",
         "orders_today", "halted_day", "closed", "traded", "data_retry", "reconciled_at", "skip_day", "data_warn")


class DataUnreliable(Exception):
    """Prices are missing / stale / too patchy to decide on: place no orders."""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def blank() -> dict:
    return {"running": False, "mode": None, "config": {}, "capital_usd": 0.0, "limits": dict(DEFAULT_LIMITS), "started_at": None,
            "stopped_at": None, "last_run": None, "next_run": None, "last_decision_day": None, "last_decision": None, "watch": [],
            "events": [], "orders": [], "positions": {}, "pending": [], "closed": [], "halted_day": None, "traded": {},
            "orders_today": {"day": None, "n": 0}, "pnl": {"realized": 0.0, "day": None, "day_realized": 0.0}, "data_retry": 0,
            "reconciled_at": 0, "skip_day": None, "data_warn": 0}


class UsStateStore:
    """One system's state as JSON in the app database (kv 'us_bot:<id>'), so the app shows it and a restart resumes it."""

    _lock = threading.RLock()

    def __init__(self, repos, system_id: str):
        self.repos, self.system_id = repos, system_id

    def load(self) -> dict:
        raw, _ = self.repos.kv.get(KEY.format(self.system_id))
        try:
            st = json.loads(raw) if raw else {}
        except ValueError:
            st = {}
        return {**blank(), **(st if isinstance(st, dict) else {})}

    def update(self, fn) -> dict:
        with self._lock:
            st = self.load()
            fn(st)
            self.repos.kv.set(KEY.format(self.system_id), json.dumps(st, default=str))
            return st


# ───────────────────────────────────────────────────────────── small helpers
def minutes(now: datetime) -> int:
    return now.hour * 60 + now.minute


def px_round(x: float) -> float:
    return round(float(x), 2 if x >= 1 else 4)


def funds_value(funds) -> float | None:
    """Spendable USD from the Upstox funds payload (field names UNVERIFIED: looks for the usual ones, one level deep)."""
    names = ("available_margin", "available_balance", "available_funds", "buying_power", "available_cash", "cash", "balance")
    if not isinstance(funds, dict):
        return None
    for scope in [funds] + [v for v in funds.values() if isinstance(v, dict)]:
        for n in names:
            v = scope.get(n)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
                return float(v)
    return None


def status_of(o: dict) -> str:
    s = str(o.get("status") or "").strip().lower().replace(" ", "_")
    return "done" if s in DONE else "dead" if s in DEAD else "open"


def order_symbol(o: dict) -> str:
    s = o.get("trading_symbol") or o.get("symbol") or str(o.get("instrument_key") or "").split("|")[-1]
    return str(s).upper()


def _num(o: dict, *names) -> float | None:
    for n in names:
        try:
            v = float(o.get(n))
            if math.isfinite(v) and v > 0:
                return v
        except (TypeError, ValueError):
            pass
    return None


_LOCKS: dict[str, threading.Lock] = defaultdict(threading.Lock)      # one per system, shared by every engine instance
_HOL: dict[int, dict] = {}              # broker id -> {day, set} | {fail, warned}: the holiday list is fetched once a day
_broker_cache: dict[str, UsBroker] = {}
_instruments = None


def make_broker(settings) -> UsBroker | None:
    """A UsBroker for the saved Upstox token (shared instrument list + rate limiters per token), or None when not logged in."""
    global _instruments
    token = getattr(settings, "upstox_access_token", "") or ""
    if not token:
        return None
    if token not in _broker_cache:
        from .broker import Instruments

        _instruments = _instruments or Instruments()
        _broker_cache.clear()
        _broker_cache[token] = UsBroker(token, _instruments)
    return _broker_cache[token]


def exposure(st: dict, exclude: str | None = None) -> float:
    """USD at work: open positions at cost + live/queued BUYs not yet filled - SELLs not yet filled."""
    tot = sum(float(p["qty"]) * float(p["entry"]) for p in st["positions"].values())
    for p in st["pending"]:
        if p.get("id") == exclude or p.get("status") not in ("open", "queued", "unknown"):
            continue
        v = float(p.get("usd") or 0) or float(p.get("qty") or 0) * float(p.get("ref") or 0)
        tot += v if p["side"] == "BUY" else -v
    return max(0.0, tot)


def guard(st: dict, side: str, symbol: str, usd: float, qty: float | None = None, *, funds: float | None = None,
          live: bool = False, exclude: str | None = None, force: bool = False, day: str | None = None) -> str | None:
    """The last gate before ANY order (paper or live). Returns the reason it is refused, or None. May set st['halted_day']."""
    day = day or datetime.now(ET).date().isoformat()
    lim = {**DEFAULT_LIMITS, **(st.get("limits") or {})}
    cap = float(st.get("capital_usd") or 0)
    if not force and not st.get("running"):
        return "system is stopped"
    if side not in ("BUY", "SELL") or not symbol:
        return "bad order"
    if live and st.get("mode") != "live":
        return "state is not live"
    if not isinstance(usd, (int, float)) or not math.isfinite(usd) or not (MIN_ORDER <= usd <= MAX_ORDER):
        return f"order value {usd!r} outside ${MIN_ORDER:.0f}..${MAX_ORDER:,.0f}"
    n = int((st.get("orders_today") or {}).get("n", 0)) if (st.get("orders_today") or {}).get("day") == day else 0
    if n >= (lim["max_orders_per_day"] if side == "BUY" else lim["max_orders_per_day"] * 3):
        return f"max orders per day reached ({n})"
    if side == "SELL":
        held = float((st["positions"].get(symbol) or {}).get("qty", 0))
        if held <= 0:
            return f"no {symbol} held by this system (no shorting)"
        if qty is not None and qty > held + 1e-9:
            return f"cannot sell {qty:g} {symbol}: only {held:g} held (no shorting)"
        return None
    if st.get("halted_day") == day:
        return "daily loss cap reached: no new buys today"
    realized = float((st.get("pnl") or {}).get("day_realized", 0)) if (st.get("pnl") or {}).get("day") == day else 0.0
    if realized <= -lim["max_daily_loss_pct"] / 100 * cap:
        st["halted_day"] = day
        return f"daily loss cap reached ({realized:.2f} <= -{lim['max_daily_loss_pct']:g}% of ${cap:,.0f})"
    if cap <= 0:
        return "no capital set"
    if exposure(st, exclude) + usd > cap + 1e-6:
        return f"over the system capital cap: ${exposure(st, exclude):,.2f} at work + ${usd:,.2f} > ${cap:,.2f}"
    if live:
        if funds is None:
            return "funds unknown"
        if usd > funds + 1e-6:
            return f"not enough funds: ${usd:,.2f} > ${funds:,.2f}"
    return None


class Ctx:
    """Everything one tick works on. Events are collected here and merged into the stored state on save."""

    def __init__(self, eng: "UsEngine", sid: str, st: dict, now: datetime, broker, force: bool = False):
        self.eng, self.sid, self.st, self.now, self.broker, self.force = eng, sid, st, now, broker, force
        self.day = now.date().isoformat()
        self.events: list[dict] = []
        self.funds: float | None = None
        self.holdings: list[dict] | None = None

    @property
    def live(self) -> bool:
        return self.st.get("mode") == "live"

    def event(self, msg: str, level: str = "info", symbol: str | None = None) -> None:
        self.events.insert(0, {"time": now_iso(), "level": level, "symbol": symbol, "message": msg})
        getattr(log, "error" if level == "error" else "warning" if level == "warn" else "info")("[US %s] %s", self.sid, msg)
        if level in ("trade", "error"):
            self.eng.push(f"US {self.sid}: {level}", msg)


class UsEngine:
    def __init__(self, repos, settings, broker_factory=None, data=us_data, notify=None, clock=None):
        self.repos, self.settings, self.data = repos, settings, data
        self.broker_factory = broker_factory or (lambda: make_broker(settings))
        self.notify = notify
        self.clock = clock or (lambda: datetime.now(ET))
        self._locks = _LOCKS

    # ------------------------------------------------------------------ plumbing
    def now(self) -> datetime:
        return self.clock().astimezone(ET)

    def store(self, sid: str) -> UsStateStore:
        return UsStateStore(self.repos, sid)

    def push(self, title: str, body: str) -> None:
        if self.notify:
            try:
                self.notify(title, body)
            except Exception as exc:
                log.info("US push failed: %s", exc)

    def _broker(self):
        try:
            return self.broker_factory()
        except Exception as exc:
            log.warning("US broker unavailable: %s", exc)
            return None

    # ------------------------------------------------------------------ calendar
    def _holidays(self, broker) -> set | None:
        today, k = self.now().date().isoformat(), id(broker)
        hit = _HOL.get(k) or {}
        if hit.get("day") == today:
            return hit["set"]
        if time.time() - hit.get("fail", 0) < 300:
            return None
        try:
            out = set()
            for h in broker.holidays():
                v = (h or {}).get("date") or (h or {}).get("holiday_date") if isinstance(h, dict) else h
                if isinstance(v, (int, float)):
                    v = datetime.fromtimestamp(v / 1000 if v > 1e11 else v, ET).date().isoformat()
                if isinstance(v, str) and re.match(r"^\d{4}-\d{2}-\d{2}", v):
                    out.add(v[:10])
            _HOL[k] = {"day": today, "set": out}
            return out
        except Exception as exc:
            if not hit.get("warned"):
                log.warning("US holiday list unavailable (%s): treating the market as closed", exc)
            _HOL[k] = {"fail": time.time(), "warned": True}
            return None

    def holiday(self, day: date, broker) -> bool | None:
        """True / False, or None when it can't be known (no broker, or the list is unavailable)."""
        if broker is None:
            return None
        hol = self._holidays(broker)
        return None if hol is None else day.isoformat() in hol

    def is_trading_day(self, day: date, broker) -> bool:
        """Weekday and not a holiday. Holiday list unavailable (with a broker) = closed. No broker (paper only): weekday, and the
        data check (today's SPY bar must exist) catches a holiday."""
        if day.weekday() >= 5:
            return False
        if broker is None:
            return True
        h = self.holiday(day, broker)
        return h is False

    def next_run(self, sid: str, now: datetime) -> str:
        kind = S.US_SYSTEMS[sid]["kind"]
        m = minutes(now)
        if kind == "intraday":
            if now.weekday() < 5 and OPEN_MIN <= m < CLOSE_MIN:
                t = now + timedelta(seconds=30)
            else:
                d = now.date() + timedelta(days=0 if now.weekday() < 5 and m < OPEN_MIN else 1)
                while d.weekday() >= 5:
                    d += timedelta(days=1)
                t = datetime(d.year, d.month, d.day, 9, 30, tzinfo=ET)
        else:
            d = now.date() if m < DECIDE_MIN else now.date() + timedelta(days=1)
            while d.weekday() >= 5:
                d += timedelta(days=1)
            t = datetime(d.year, d.month, d.day, 16, 20, tzinfo=ET)
        return t.astimezone(timezone.utc).isoformat(timespec="seconds")

    # ------------------------------------------------------------------ data
    def _fetch_daily(self, symbols: list[str], years: int = 2) -> tuple[dict, dict]:
        def one(s):
            try:
                return s, self.data.fetch_daily(s, years), None
            except Exception as exc:                       # DataError or anything odd: that symbol is unusable
                return s, None, str(exc)[:120]
        with ThreadPoolExecutor(max_workers=8) as pool:
            res = list(pool.map(one, symbols))
        return {s: df for s, df, e in res if df is not None and len(df)}, {s: e or "no data" for s, df, e in res if df is None or not len(df)}

    # ------------------------------------------------------------------ decisions (read-only)
    def equity(self, st: dict, prices: dict) -> float:
        cap = float(st.get("capital_usd") or 0)
        unreal = sum((float(prices.get(s) or p["entry"]) - float(p["entry"])) * float(p["qty"]) for s, p in st["positions"].items())
        return max(0.0, min(cap, cap + float((st["pnl"] or {}).get("realized", 0)) + unreal))

    def decide(self, sid: str, st: dict, now: datetime, require_day: date | None = None) -> dict:
        """Orders the system wants NOW (nothing is sent). Raises DataUnreliable when prices can't be trusted."""
        cfg = S.make_config(sid, st.get("config") or None)
        if S.US_SYSTEMS[sid]["kind"] == "intraday":
            return self._decide_orb(sid, st, cfg, now)
        return self._decide_daily(sid, st, cfg, require_day)

    def _decide_daily(self, sid, st, cfg, require_day) -> dict:
        universe = list(DEFAULT_STOCKS) if sid == "us_52w" else list(cfg.symbols)
        need = list(dict.fromkeys(universe + ["SPY"]))
        optional = [cfg.cash_symbol, cfg.cash_fallback] if sid == "us_dual" else []
        frames, failed = self._fetch_daily(need + optional)
        spy = frames.get("SPY")
        if spy is None:
            raise DataUnreliable(f"SPY missing ({failed.get('SPY')})")
        as_of = pd.Timestamp(spy["Time"].iloc[-1]).date()
        if require_day and as_of != require_day:
            raise DataUnreliable(f"SPY is stale (last bar {as_of}, expected {require_day})")
        bad = dict(failed)
        for s in need:
            if s in frames and require_day and pd.Timestamp(frames[s]["Time"].iloc[-1]).date() != require_day:
                bad[s] = f"stale (last bar {pd.Timestamp(frames[s]['Time'].iloc[-1]).date()})"
                frames.pop(s)
        bad = {s: e for s, e in bad.items() if s in need}
        if len(bad) > MAX_FAIL_FRAC * len(need):
            raise DataUnreliable(f"{len(bad)}/{len(need)} symbols failed: " + ", ".join(sorted(bad)[:8]))
        last = {s: float(df["Close"].iloc[-1]) for s, df in frames.items()}
        eq = self.equity(st, last)
        pend = {(p["symbol"], p["side"]) for p in st["pending"] if p.get("status") in ("open", "queued", "unknown")}
        held = {s: {"entry": p["entry"], "qty": p["qty"]} for s, p in st["positions"].items() if (s, "SELL") not in pend}
        out = {"as_of": as_of.isoformat(), "buys": [], "sells": [], "watch": [], "skipped": [], "data_failed": bad}

        def sell(s, reason, usd=None, full=True):
            p = st["positions"].get(s)
            if p and s in last and (s, "SELL") not in pend:
                out["sells"].append({"symbol": s, "side": "SELL", "ref": last[s], "qty": p["qty"] if full else None,
                                     "usd": round(p["qty"] * last[s], 2) if full else usd, "reason": reason})

        def buy(s, usd, reason, add=False, **kw):
            if s in last and (s, "BUY") not in pend and (add or s not in st["positions"]):
                out["buys"].append({"symbol": s, "side": "BUY", "ref": last[s], "usd": round(usd, 2), "reason": reason, **kw})

        if sid == "us_52w":
            dec = S.scan({s: frames[s] for s in universe if s in frames}, held, eq, cfg)
            for x in dec["sells"]:
                sell(x["symbol"], x["reason"])
            for x in dec["buys"]:
                buy(x["symbol"], x["usd"], x["reason"])
            out["watch"] = dec["watch"]
        elif sid == "us_dual":
            dates = pd.to_datetime(spy["Time"])
            prev = dates.iloc[-2] if len(dates) > 1 else None
            out["watch"] = [{"symbol": "rebalance", "note": f"{cfg.rebalance}; today {as_of}"}]
            if S.is_rebalance_day(as_of, prev, cfg):
                target = S.target_weights(frames, pd.Timestamp(as_of), cfg)
                out["watch"] = [{"symbol": s, "weight": round(w, 3)} for s, w in target.items()]
                hold_usd = {s: p["qty"] * last.get(s, p["entry"]) for s, p in held.items()}
                for o in S.rebalance_orders(target, hold_usd, eq, cfg):
                    if o["side"] == "SELL":
                        sell(o["symbol"], o["reason"], o["usd"], full=o["reason"].startswith("Not in target"))
                    else:
                        buy(o["symbol"], o["usd"], o["reason"], add=True, min_usd=cfg.min_order_usd)
            else:
                out["skipped"].append("not a rebalance day")
        else:                                                  # us_rsi2
            for s in cfg.symbols:
                if s not in frames:
                    out["skipped"].append(f"{s}: no data")
                    continue
                p = st["positions"].get(s)
                pos = None
                if p:
                    opened = date.fromisoformat(str(p.get("opened_at") or as_of)[:10])
                    pos = {"entry": p["entry"], "held_days": int(np.busday_count(opened, as_of)) + 1}
                sig = S.rsi2_signal(frames[s], pos, cfg)
                out["watch"].append({"symbol": s, "action": sig["action"], "reason": sig["reason"]})
                if sig["action"] == "SELL":
                    sell(s, sig["reason"])
                elif sig["action"] == "BUY":
                    buy(s, eq * cfg.position_pct / 100, sig["reason"], stop=sig.get("stop"), min_usd=cfg.min_order_usd)
        # size the buys to what is left of the capital cap
        remaining = max(0.0, float(st["capital_usd"]) - exposure(st) + sum(x["usd"] for x in out["sells"]))
        kept = []
        for b in out["buys"]:
            usd = min(b["usd"], remaining)
            floor = max(b.pop("min_usd", 0) or 0, getattr(cfg, "min_order_usd", 0) or 0)
            if usd < floor or usd < MIN_ORDER:
                out["skipped"].append(f"{b['symbol']}: ${usd:,.0f} left is under the ${floor:,.0f} minimum order")
                continue
            b["usd"] = round(usd, 2)
            remaining -= usd
            kept.append(b)
        out["buys"] = kept
        return out

    def _orb_frames(self, cfg) -> tuple[dict, dict]:
        def one(s):
            try:
                return s, self.data.fetch_intraday(s, f"{cfg.bar_min}m", 5, max_age=10), None
            except Exception as exc:
                return s, None, str(exc)[:120]
        with ThreadPoolExecutor(max_workers=6) as pool:
            res = list(pool.map(one, cfg.symbols))
        return {s: df for s, df, e in res if df is not None}, {s: e for s, df, e in res if df is None}

    def _decide_orb(self, sid, st, cfg, now) -> dict:
        frames, failed = self._orb_frames(cfg)
        if not frames:
            raise DataUnreliable("no fresh intraday bars (" + "; ".join(f"{s}: {e}" for s, e in list(failed.items())[:3]) + ")")
        naive = now.replace(tzinfo=None)
        today = pd.Timestamp(naive).normalize()
        traded = set((st.get("traded") or {}).get("symbols", [])) if (st.get("traded") or {}).get("day") == now.date().isoformat() else set()
        out = {"as_of": now.isoformat(timespec="seconds"), "buys": [], "sells": [], "watch": [], "skipped": [], "data_failed": failed}
        prices = {}
        for s, df in frames.items():
            d = df[pd.to_datetime(df["Time"]).dt.normalize() < today]
            prev = float(d["Close"].iloc[-1]) if len(d) else None
            p = st["positions"].get(s)
            sig = S.orb_signal(df, prev, {"entry": p["entry"], "stop": p.get("stop"), "target": p.get("target")} if p else None,
                               cfg, naive, s in traded)
            prices[s] = float(df["Close"].iloc[-1])
            out["watch"].append({"symbol": s, "action": sig["action"], "reason": sig["reason"]})
            if sig["action"] == "SELL" and p:
                out["sells"].append({"symbol": s, "side": "SELL", "ref": prices[s], "qty": p["qty"], "usd": round(p["qty"] * prices[s], 2),
                                     "reason": sig["reason"]})
            elif sig["action"] == "BUY":
                out["buys"].append({"symbol": s, "side": "BUY", "ref": prices[s], "reason": sig["reason"], "stop": sig["stop"],
                                    "target": sig["target"]})
        eq = self.equity(st, prices)
        slots = cfg.max_positions - len(st["positions"]) - len([p for p in st["pending"] if p["side"] == "BUY" and p.get("status") in ("open", "unknown")])
        remaining = max(0.0, float(st["capital_usd"]) - exposure(st))
        kept = []
        for b in out["buys"]:
            per = b["ref"] - b["stop"]
            usd = min(eq * cfg.risk_pct / 100 / per * b["ref"], eq * cfg.position_pct / 100, remaining)
            if len(kept) >= slots:
                out["skipped"].append(f"{b['symbol']}: max positions ({cfg.max_positions})")
            elif usd < max(cfg.min_order_usd, MIN_ORDER):
                out["skipped"].append(f"{b['symbol']}: size ${usd:,.0f} under the ${cfg.min_order_usd:,.0f} minimum")
            else:
                b["usd"] = round(usd, 2)
                remaining -= usd
                kept.append(b)
        out["buys"] = kept
        return out

    # ------------------------------------------------------------------ tick
    def tick(self, sid: str) -> None:
        lock = self._locks[sid]
        if not lock.acquire(blocking=False):
            return
        try:
            self._tick(sid)
        finally:
            lock.release()

    def _alive(self, c: Ctx) -> bool:
        return c.force or bool(self.store(c.sid).load().get("running"))

    def _save(self, c: Ctx) -> None:
        def merge(cur: dict) -> None:
            for k in OWNED:
                cur[k] = c.st[k]
            cur["events"] = (c.events + cur.get("events", []))[:MAX_EVENTS]
        self.store(c.sid).update(merge)

    def _roll_day(self, c: Ctx) -> None:
        st = c.st
        if st["pnl"].get("day") != c.day:
            st["pnl"].update(day=c.day, day_realized=0.0)
        if st["orders_today"].get("day") != c.day:
            st["orders_today"] = {"day": c.day, "n": 0}
        if st["traded"].get("day") != c.day:
            st["traded"] = {"day": c.day, "symbols": []}

    def _tick(self, sid: str) -> None:
        st = self.store(sid).load()
        if not st.get("running"):
            return
        now = self.now()
        broker = self._broker()
        c = Ctx(self, sid, st, now, broker)
        self._roll_day(c)
        try:
            if c.live:
                self._live_tick(c)
            else:
                self._paper_exec(c)
            if S.US_SYSTEMS[sid]["kind"] == "intraday":
                self._orb(c)
            else:
                self._daily(c)
        except Exception as exc:                               # never let one bad tick stop the loop; the state is still saved
            log.exception("US %s tick failed", sid)
            c.event(f"tick failed: {exc.__class__.__name__}: {exc}"[:300], "error")
        st["last_run"] = now_iso()
        st["next_run"] = self.next_run(sid, now)
        self._save(c)

    def _live_ok(self, c: Ctx) -> bool:
        """Live orders only with: state live, the app in LIVE mode, an Upstox login."""
        from screener.paper import TradingMode

        why = ("Upstox is not connected: no live orders" if c.broker is None else
               "the app is in PAPER mode: live system does nothing until it is switched back" if TradingMode.get(self.repos) != "live" else None)
        if why:
            last = (c.events or c.st["events"] or [{}])[0].get("message")
            if last != why:                                    # said once, not every 30 s
                c.event(why, "warn")
            return False
        return True

    # ------------------------------------------------------------------ daily systems
    def _daily(self, c: Ctx) -> None:
        st, now = c.st, c.now
        if st["last_decision_day"] == c.day or minutes(now) < DECIDE_MIN or time.time() < float(st.get("data_retry") or 0):
            return
        if not self.is_trading_day(now.date(), c.broker):
            if st["skip_day"] != c.day:
                st["skip_day"] = c.day
                c.event("US market closed today (weekend or holiday): no decision", "info")
            return
        if c.live and not self._live_ok(c):
            return
        try:
            dec = self.decide(c.sid, st, now, require_day=now.date())
        except DataUnreliable as exc:
            st["data_retry"] = time.time() + 600
            c.event(f"data unreliable, no orders: {exc}", "warn")
            return
        st["last_decision_day"] = c.day
        st["watch"] = dec["watch"]
        st["last_decision"] = {**dec, "at": now_iso()}
        c.event(f"Decision for {dec['as_of']}: {len(dec['buys'])} buy(s), {len(dec['sells'])} sell(s)"
                + (f"; skipped: {'; '.join(dec['skipped'][:3])}" if dec["skipped"] else ""), "info")
        for o in dec["sells"] + dec["buys"]:
            self._place(c, o, immediate=False)

    # ------------------------------------------------------------------ order entry (paper + live)
    def _log_order(self, c: Ctx, item: dict, status: str, price: float | None = None) -> None:
        for o in c.st["orders"]:
            if o["id"] == item["id"]:
                o["status"] = status
                if price:
                    o["price"] = price
                return
        c.st["orders"].insert(0, {"id": item["id"], "time": now_iso(), "symbol": item["symbol"], "side": item["side"],
                                  "qty": item.get("qty"), "price": price or item.get("limit") or item.get("ref"), "status": status,
                                  "mode": item["mode"]})
        del c.st["orders"][MAX_ORDERS:]

    def _dup(self, c: Ctx, sym: str, side: str) -> bool:
        return any(p["symbol"] == sym and p["side"] == side and p.get("status") in ("open", "queued", "unknown") for p in c.st["pending"])

    def _place(self, c: Ctx, o: dict, immediate: bool, aggressive: bool = False) -> bool:
        """Queue (paper, next session), fill now (paper, immediate) or place a DAY LIMIT (live). True if an order went out."""
        st, sym, side = c.st, o["symbol"], o["side"]
        if not self._alive(c):
            c.event(f"{side} {sym} skipped: system stopped", "warn", sym)
            return False
        if self._dup(c, sym, side):
            c.event(f"{side} {sym} skipped: an order for it is already pending", "info", sym)
            return False
        item = {"id": f"{c.sid}-{c.day}-{sym}-{side}-{int(time.time())}", "symbol": sym, "side": side, "qty": o.get("qty"),
                "usd": o.get("usd"), "ref": o["ref"], "reason": o.get("reason"), "stop": o.get("stop"), "target": o.get("target"),
                "day": c.day, "mode": st["mode"], "status": "queued", "created": now_iso()}
        if side == "SELL":
            pos = st["positions"].get(sym)
            if not pos:
                return False
            if item["qty"] is None:
                item["qty"] = round(min(float(pos["qty"]), float(o["usd"]) / o["ref"]), 6)
            item["qty"] = min(float(item["qty"]), float(pos["qty"]))
            item["usd"] = round(item["qty"] * o["ref"], 2)
        if c.live:
            return self._place_live(c, item, aggressive)
        why = guard(st, side, sym, item["usd"], item["qty"] if side == "SELL" else None, day=c.day, force=c.force)
        if why:
            c.event(f"{side} {sym} refused by guard: {why}", "warn", sym)
            return False
        if side == "BUY" and S.US_SYSTEMS[c.sid]["kind"] == "intraday":
            st["traded"]["symbols"].append(sym)
        st["pending"].append(item)
        st["orders_today"]["n"] += 1
        self._log_order(c, item, "queued")
        if immediate:
            return self._paper_fill(c, item)
        c.event(f"Queued paper {side} {sym} ${item['usd']:,.2f} for the next open: {item['reason']}", "info", sym)
        return True

    def _paper_exec(self, c: Ctx) -> None:
        """Fill queued paper orders at the first quote after 09:35 ET of a later session; expire the ones that can't."""
        queued = [p for p in c.st["pending"] if p.get("mode") == "paper" and p.get("status") == "queued"]
        if not queued:
            return
        m = minutes(c.now)
        for p in sorted(queued, key=lambda p: p["side"] != "SELL"):
            age = (c.now.date() - date.fromisoformat(p["day"])).days
            if age > 5:
                self._resolve(c, p, "expired")
                c.event(f"{p['side']} {p['symbol']} expired unfilled (older than 5 days)", "warn", p["symbol"])
            elif age >= 1 and PAPER_FILL_MIN <= m < LAST_FILL_MIN and self.is_trading_day(c.now.date(), c.broker):
                self._paper_fill(c, p)
            elif age >= 1 and m >= LAST_FILL_MIN and self.is_trading_day(c.now.date(), c.broker):
                self._resolve(c, p, "expired")
                c.event(f"{p['side']} {p['symbol']} not filled today (no usable quote): expired", "warn", p["symbol"])

    def _resolve(self, c: Ctx, item: dict, status: str, price: float | None = None) -> None:
        c.st["pending"] = [p for p in c.st["pending"] if p["id"] != item["id"]]
        self._log_order(c, item, status, price)

    def _paper_fill(self, c: Ctx, item: dict) -> bool:
        st, sym, side = c.st, item["symbol"], item["side"]
        try:
            px = float(self.data.quote(sym))
        except Exception as exc:
            if c.now.date().isoformat() == item["day"] and S.US_SYSTEMS[c.sid]["kind"] == "intraday":
                self._resolve(c, item, "rejected")
            c.event(f"{side} {sym}: no quote ({str(exc)[:80]})", "warn", sym)
            return False
        if not px > 0 or abs(px / item["ref"] - 1) > 0.12:
            self._resolve(c, item, "rejected")
            c.event(f"{side} {sym} not filled: price {px:.2f} is >12% from the reference {item['ref']:.2f}", "warn", sym)
            return False
        why = guard(st, side, sym, item["usd"], item["qty"] if side == "SELL" else None, exclude=item["id"], day=c.day, force=c.force)
        if why and side == "BUY":
            self._resolve(c, item, "rejected")
            c.event(f"BUY {sym} refused by guard: {why}", "warn", sym)
            return False
        acct = UsPaperAccount(self.repos)
        try:
            if side == "BUY":
                e = acct.buy(sym, usd=item["usd"], price=px)
            else:
                have = float(acct.state()["holdings"].get(sym, {}).get("qty", 0))
                e = acct.sell(sym, min(item["qty"], have), price=px)
        except ValueError as exc:
            self._resolve(c, item, "rejected")
            c.event(f"paper {side} {sym} failed: {exc}", "warn", sym)
            return False
        self._resolve(c, item, "filled", px)
        self._apply_fill(c, item, float(e["qty"]), px)
        return True

    # ------------------------------------------------------------------ fills
    def _apply_fill(self, c: Ctx, item: dict, qty: float, price: float) -> None:
        st, sym = c.st, item["symbol"]
        if item["side"] == "BUY":
            p = st["positions"].get(sym)
            if p:
                tot = p["qty"] + qty
                p.update(entry=(p["qty"] * p["entry"] + qty * price) / tot, qty=round(tot, 9))
            else:
                st["positions"][sym] = {"qty": round(qty, 9), "entry": price, "opened_at": now_iso(), "stop": item.get("stop"),
                                        "target": item.get("target"), "reason": item.get("reason"), "mode": item["mode"], "system": c.sid}
            c.event(f"BUY {sym} {qty:g} @ {price:.2f} ({item['mode']}): {item.get('reason') or ''}", "trade", sym)
            return
        p = st["positions"].get(sym)
        if not p:
            return
        q = min(qty, float(p["qty"]))
        fees = fee_estimate(q * p["entry"])["fee"] + fee_estimate(q * price)["fee"]
        pnl = round((price - p["entry"]) * q - fees, 2)
        st["closed"].insert(0, {"symbol": sym, "qty": q, "entry": p["entry"], "exit": price, "opened_at": p.get("opened_at"),
                                "closed_at": now_iso(), "pnl": pnl, "fees": round(fees, 2), "reason": item.get("reason"),
                                "mode": item["mode"], "system": c.sid})
        del st["closed"][MAX_CLOSED:]
        st["pnl"]["realized"] = round(float(st["pnl"]["realized"]) + pnl, 2)
        st["pnl"]["day_realized"] = round(float(st["pnl"]["day_realized"]) + pnl, 2)
        left = round(float(p["qty"]) - q, 9)
        if left <= 1e-9:
            del st["positions"][sym]
        else:
            p["qty"] = left
        c.event(f"SELL {sym} {q:g} @ {price:.2f} ({item['mode']}): pnl {pnl:+.2f}; {item.get('reason') or ''}", "trade", sym)
        self._check_loss(c)

    def _check_loss(self, c: Ctx) -> None:
        st = c.st
        lim = {**DEFAULT_LIMITS, **(st.get("limits") or {})}
        if st["halted_day"] != c.day and float(st["pnl"]["day_realized"]) <= -lim["max_daily_loss_pct"] / 100 * float(st["capital_usd"]):
            st["halted_day"] = c.day
            c.event(f"Daily loss cap reached ({st['pnl']['day_realized']:+.2f}): no new buys today"
                    + ("; flattening" if S.US_SYSTEMS[c.sid]["kind"] == "intraday" else ""), "error")

    # ------------------------------------------------------------------ live orders
    def _shares(self, broker, sym: str, usd: float, px: float, qty: float | None):
        """(quantity, amount) for the order: a SELL gives its quantity; a BUY uses amount only if fractionable, else whole shares."""
        if qty is not None:
            try:
                frac = broker.instruments.fractionable(sym)
            except Exception:
                frac = False
            q = round(qty, 6) if frac else math.floor(qty)
            return (q if q > 0 else None), None
        try:
            frac = broker.instruments.fractionable(sym)
        except Exception:
            frac = False
        if frac:
            return None, round(usd, 2)
        n = math.floor(usd / px)
        return (n if n >= 1 else None), None

    def _live_funds(self, c: Ctx) -> float | None:
        if c.funds is None:
            try:
                c.funds = funds_value(c.broker.funds())
            except Exception as exc:
                c.event(f"funds unreadable: {str(exc)[:100]}", "warn")
        return c.funds

    def _place_live(self, c: Ctx, item: dict, aggressive: bool) -> bool:
        st, sym, side, broker = c.st, item["symbol"], item["side"], c.broker
        if not self._live_ok(c):
            return False
        why = guard(st, side, sym, item["usd"], item["qty"] if side == "SELL" else None, live=True, force=c.force, day=c.day,
                    funds=self._live_funds(c) if side == "BUY" else None)
        if why:
            c.event(f"{side} {sym} refused by guard: {why}", "warn", sym)
            return False
        tag = f"trdr-{c.sid}-{c.day.replace('-', '')}"
        try:
            book = broker.order_book(tag)                      # duplicates are checked against Upstox itself, never assumed
        except Exception as exc:
            c.event(f"{side} {sym} NOT placed: can't read the order book to check for duplicates ({str(exc)[:100]})", "error", sym)
            return False
        same = [x for x in book if order_symbol(x) == sym and str(x.get("transaction_type") or x.get("side")).upper() == side]
        if same and (side == "BUY" or any(status_of(x) != "dead" for x in same)):
            c.event(f"{side} {sym} not placed: an order with tag {tag} already exists ({same[0].get('status')})", "warn", sym)
            return False
        limit = px_round(item["ref"] * ((1.01 if aggressive else 1.003) if side == "BUY" else (0.99 if aggressive else 0.997)))
        qty, amount = self._shares(broker, sym, item["usd"], limit, item["qty"] if side == "SELL" else None)
        if qty is None and amount is None:
            c.event(f"{side} {sym} skipped: ${item['usd']:,.2f} buys less than one whole share at {limit:.2f}", "info", sym)
            return False
        if side == "SELL" and c.holdings is None:
            try:
                c.holdings = broker.holdings()
            except Exception as exc:
                c.event(f"SELL {sym} NOT placed: holdings unreadable ({str(exc)[:100]})", "error", sym)
                return False
        item.update(tag=tag, limit=limit, qty=qty if qty is not None else item.get("qty"), status="open")
        st["orders_today"]["n"] += 1
        if side == "BUY" and S.US_SYSTEMS[c.sid]["kind"] == "intraday":
            st["traded"]["symbols"].append(sym)
        try:
            oid = broker.place(sym, side, "LIMIT", quantity=qty, amount=amount, price=limit, tag=tag, ref_price=item["ref"],
                               holdings=c.holdings if side == "SELL" else None)
        except UsApiError as exc:
            if exc.maybe_placed:
                item.update(status="unknown", id=f"{item['id']}-unknown")
                st["pending"].append(item)
                self._log_order(c, item, "unknown")
                c.event(f"{side} {sym}: Upstox outcome UNKNOWN ({exc}); not retried: check the Upstox order book", "error", sym)
            else:
                c.event(f"{side} {sym} rejected by Upstox: {exc}", "error", sym)
            return False
        except ValueError as exc:
            c.event(f"{side} {sym} not sent (validation): {exc}", "warn", sym)
            return False
        item.update(id=oid, order_id=oid)
        st["pending"].append(item)
        self._log_order(c, item, "open", limit)
        c.event(f"Placed LIVE {side} {sym} {qty if qty is not None else '$' + format(amount, '.2f')} limit {limit} ({tag}): {item['reason']}",
                "trade", sym)
        return True

    def _live_tick(self, c: Ctx) -> None:
        """Reconcile live orders with the order book, then the positions with Upstox holdings (holdings are the truth)."""
        st = c.st
        if c.broker is None or time.time() - float(st.get("reconciled_at") or 0) < 45:
            return
        live_pending = [p for p in st["pending"] if p.get("mode") == "live"]
        if not live_pending and not st["positions"]:
            return
        st["reconciled_at"] = time.time()
        for tag in {p.get("tag") for p in live_pending if p.get("tag")}:
            try:
                book = c.broker.order_book(tag)
            except Exception as exc:
                c.event(f"reconcile: order book unreadable ({str(exc)[:100]})", "warn")
                return
            by_id = {str(x.get("order_id")): x for x in book}
            for p in [p for p in live_pending if p.get("tag") == tag]:
                o = by_id.get(str(p.get("order_id"))) or (next((x for x in book if p.get("status") == "unknown" and order_symbol(x) == p["symbol"]
                                                                and str(x.get("transaction_type")).upper() == p["side"]), None))
                if o is None:
                    if (c.now.date() - date.fromisoformat(p["day"])).days > 5:
                        self._resolve(c, p, "unknown")
                        c.event(f"{p['side']} {p['symbol']} not found in the order book after 5 days: dropped, check Upstox", "error", p["symbol"])
                    continue
                kind, filled = status_of(o), _num(o, "filled_quantity", "executed_quantity", "traded_quantity")
                avg = _num(o, "average_price", "avg_price", "average_traded_price", "price") or p.get("limit")
                if kind == "done" or (kind == "dead" and filled):
                    self._resolve(c, p, "filled", avg)
                    self._apply_fill(c, p, filled or float(p.get("qty") or 0) or float(p["usd"]) / avg, avg)
                elif kind == "dead":
                    self._resolve(c, p, str(o.get("status")).lower())
                    c.event(f"{p['side']} {p['symbol']} order {o.get('status')}: nothing filled", "warn", p["symbol"])
        try:
            hold = c.broker.holdings()
        except Exception as exc:
            c.event(f"reconcile: holdings unreadable ({str(exc)[:100]})", "warn")
            return
        c.holdings = hold
        for sym, p in list(st["positions"].items()):
            if any(x["symbol"] == sym and x.get("status") in ("open", "unknown") for x in st["pending"]):
                continue
            have = next((float(h.get("available_quantity", h.get("quantity", 0)) or 0) for h in hold if str(h.get("trading_symbol", "")).upper() == sym), 0.0)
            if have <= 1e-9:
                del st["positions"][sym]
                c.event(f"{sym} is no longer in Upstox holdings: removed from this system's positions", "warn", sym)
            elif have < p["qty"] - 1e-9:
                c.event(f"{sym}: holdings show {have:g} < tracked {p['qty']:g}: corrected", "warn", sym)
                p["qty"] = have

    # ------------------------------------------------------------------ intraday ORB
    def _orb(self, c: Ctx) -> None:
        st, now = c.st, c.now
        m = minutes(now)
        cfg = S.make_config(c.sid, st.get("config") or None)
        if m < OPEN_MIN or m >= CLOSE_MIN or not self.is_trading_day(now.date(), c.broker):
            return
        if c.live and not self._live_ok(c):
            return
        flat = m >= cfg.flatten_min or st["halted_day"] == c.day
        if flat:
            for sym, p in list(st["positions"].items()):
                try:
                    ref = float(self.data.quote(sym))
                except Exception:
                    ref = float(p["entry"])
                    c.event(f"flatten {sym}: no quote, using entry as the reference", "warn", sym)
                self._place(c, {"symbol": sym, "side": "SELL", "ref": ref, "qty": p["qty"], "usd": p["qty"] * ref,
                                "reason": "Flatten before the close" if m >= cfg.flatten_min else "Daily loss cap: flatten"},
                            immediate=True, aggressive=True)
            if c.live:
                for p in [p for p in st["pending"] if p["side"] == "BUY" and p.get("status") == "open" and p.get("order_id")]:
                    try:
                        c.broker.cancel(p["order_id"])
                        self._resolve(c, p, "cancelled")
                        c.event(f"cancelled unfilled BUY {p['symbol']} before the close", "info", p["symbol"])
                    except Exception as exc:
                        c.event(f"could not cancel BUY {p['symbol']} ({str(exc)[:80]}): cancel it in Upstox", "error", p["symbol"])
            return
        if m >= LAST_FILL_MIN:
            return
        try:
            dec = self.decide(c.sid, st, now)
        except DataUnreliable as exc:
            if time.time() - float(st.get("data_warn") or 0) > 600:
                st["data_warn"] = time.time()
                c.event(f"data unreliable, no orders: {exc}", "warn")
            return
        st["watch"] = dec["watch"]
        st["last_decision"] = {**dec, "at": now_iso()}
        for o in dec["sells"]:
            c.event(f"Exit signal {o['symbol']}: {o['reason']}", "info", o["symbol"])
            self._place(c, o, immediate=True)
        for o in dec["buys"]:
            try:
                o["ref"] = float(self.data.quote(o["symbol"]))
            except Exception as exc:
                c.event(f"BUY {o['symbol']} skipped: no live quote ({str(exc)[:80]})", "warn", o["symbol"])
                continue
            c.event(f"Entry signal {o['symbol']}: {o['reason']}", "info", o["symbol"])
            self._place(c, o, immediate=True)

    # ------------------------------------------------------------------ stop
    def stop(self, sid: str, close_all: bool = False) -> dict:
        """Stop now (no new decisions or orders), cancel this system's open live orders, optionally sell what it holds."""
        store = self.store(sid)
        store.update(lambda st: st.update(running=False, stopped_at=now_iso()))
        with self._locks[sid]:
            st = store.load()
            c = Ctx(self, sid, st, self.now(), self._broker(), force=True)
            self._roll_day(c)
            c.event("Stopped" + (" and closing positions" if close_all else ""), "warn")
            if c.live and c.broker is not None:
                for tag in {p.get("tag") for p in st["pending"] if p.get("tag")}:
                    try:
                        for o in c.broker.order_book(tag):
                            if status_of(o) == "open":
                                c.broker.cancel(str(o["order_id"]))
                                c.event(f"cancelled open order {o.get('order_id')} {order_symbol(o)}", "info")
                    except Exception as exc:
                        c.event(f"could not cancel orders for {tag} ({str(exc)[:100]}): check Upstox", "error")
            for p in list(st["pending"]):
                if p.get("mode") == "paper" or p.get("status") != "unknown":
                    self._resolve(c, p, "cancelled")
            if close_all:
                for sym, p in list(st["positions"].items()):
                    try:
                        ref = float(self.data.quote(sym))
                    except Exception as exc:
                        c.event(f"cannot close {sym}: no quote ({str(exc)[:80]}): sell it by hand", "error", sym)
                        continue
                    self._place(c, {"symbol": sym, "side": "SELL", "ref": ref, "qty": p["qty"], "usd": p["qty"] * ref,
                                    "reason": "Stopped: close all"}, immediate=True, aggressive=True)
            self._save(c)
        return store.load()
