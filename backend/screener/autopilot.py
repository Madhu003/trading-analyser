"""
Intraday autopilot — a day plan that trades an intraday system (9/21 EMA) by itself, inside limits you set.

  1. You write a plan for today: the stocks (any NSE index list) and/or indices (traded with options),
     the budget, how many positions at once, stop-loss / target, the day's loss limit and the times.
  2. preview(plan) runs every safety check and returns a one-time confirmation token. Nothing trades yet.
  3. arm(token) — only after you've read the confirmation popup and pressed the button — starts it.
  4. The scheduler calls tick() every 30 s. On every newly closed candle it reads the EMA signal of each
     stock: a fresh bullish crossover buys (shares, or a call option for an index), a bearish one sells
     (an index flips to a put). Stop-loss and target are watched on the live price. New entries stop at
     the last-entry time; everything is sold at the square-off time or when the loss limit is reached.
  5. Pause (no new entries), Stop (sell everything now) and the loss limit are always available.

Trading mode (live / paper) is fixed when the plan is armed. In paper mode fills are simulated at the
live price with virtual money and nothing is sent to Upstox. Equity is long-only (intraday product "I").

Positions are rows of the option_positions table (segment = equity | option, plan_id = the plan), so the
order tracker, the books and the paper account count them like every other EMA trade.
"""
from __future__ import annotations

import json
import logging
import math
from dataclasses import asdict, dataclass, field, fields
from datetime import date, datetime, timedelta
from threading import Lock
from typing import Any, Callable, Protocol

from .constants import LOGGER_NAME, ORDER_MODE_LIVE, ORDER_MODE_PAPER, Limits, OrderLogStatus, Side, Upstox
from .ema import TIMEFRAMES, EmaSettings, EmaSignal
from .options import OptStatus, estimate_charges, tick_round
from .orders import Check, ConfirmationTokens, OrderError, now_ist
from .repositories import Repositories
from .settings import Settings

log = logging.getLogger(LOGGER_NAME)

KIND_ARM = "autopilot_arm"
SEG_EQUITY, SEG_OPTION = "equity", "option"
AUTOPILOT_TIMEFRAMES = ("5m", "15m", "30m")
MAX_WATCH = 500        # Upstox LTP takes at most 500 instruments per request
MARKET_OPEN = "09:15"
PENDING_BUY_SECONDS = 180      # live: a buy not filled in 3 min is cancelled
PENDING_EXIT_SECONDS = 90      # live: an unfilled sell is cancelled and sent again at the new price


class PlanStatus:
    ARMED = "armed"        # waiting for the start time
    RUNNING = "running"
    PAUSED = "paused"      # no new entries; exits still run
    STOPPED = "stopped"    # stopped by you or by the loss limit
    DONE = "done"          # square-off time reached


ACTIVE_PLAN = (PlanStatus.ARMED, PlanStatus.RUNNING, PlanStatus.PAUSED)
ACTIVE_POS = (OptStatus.PENDING, OptStatus.OPEN, OptStatus.EXITING)


def estimate_equity_charges(buy_value: float, sell_value: float) -> float:
    """NSE intraday equity charges for one round trip (approximate, flat-fee broker)."""
    brokerage = min(20.0, 0.0003 * buy_value) + min(20.0, 0.0003 * sell_value)
    stt = 0.00025 * sell_value
    exchange = 0.0000297 * (buy_value + sell_value)
    sebi = 0.000001 * (buy_value + sell_value)
    gst = 0.18 * (brokerage + exchange + sebi)
    stamp = 0.00003 * buy_value
    return round(brokerage + stt + exchange + sebi + gst + stamp, 2)


def charges_for(segment: str, buy_value: float, sell_value: float) -> float:
    return estimate_equity_charges(buy_value, sell_value) if segment == SEG_EQUITY else estimate_charges(buy_value, sell_value)


def segment_of(key: str) -> str:
    """Indices can't be bought as shares: they are traded with options. Everything else is equity."""
    return SEG_OPTION if str(key).startswith("NSE_INDEX") else SEG_EQUITY


def _hm(s: str) -> tuple[int, int]:
    h, m = (int(x) for x in str(s).split(":"))
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ValueError
    return h, m


SYSTEMS = {"ema": "9/21 EMA crossover", "orb": "Opening range breakout"}


def orb_signal(df, cfg: "PlanConfig", inst: dict, now: datetime) -> dict:
    """Opening range breakout on closed candles of today. The range = high/low of the candles that start in the first
    cfg.orb_minutes after 09:15. A bar that CLOSES above the range high is bullish, below the low bearish; it is a fresh
    signal only on the first closed bar of that side (like a crossover), so the plan acts once per breakout."""
    today = now.date().isoformat()
    d = df[df["Time"].dt.strftime("%Y-%m-%d") == today].reset_index(drop=True)
    if d.empty:
        raise ValueError("no candles today yet")
    step = TIMEFRAMES[cfg.timeframe]["interval"]
    closed = d[d["Time"] + timedelta(minutes=step) <= now.replace(tzinfo=None)]
    open_ = d["Time"].iloc[0].replace(hour=9, minute=15, second=0, microsecond=0)
    in_range = closed["Time"] < open_ + timedelta(minutes=cfg.orb_minutes)
    rng, after = closed[in_range], closed[~in_range].reset_index(drop=True)
    need = open_ + timedelta(minutes=cfg.orb_minutes)
    if rng.empty or closed["Time"].iloc[-1] + timedelta(minutes=step) < need or after.empty:
        raise ValueError(f"the opening range ({cfg.orb_minutes} min) is not complete yet")
    hi, lo = float(rng["High"].max()), float(rng["Low"].min())
    side = [1 if c > hi else -1 if c < lo else 0 for c in after["Close"]]
    last, prev = side[-1], (side[-2] if len(side) > 1 else 0)
    bar = after.iloc[-1]
    trend = "bearish" if last < 0 else "bullish" if last > 0 else ("bullish" if bar["Close"] >= (hi + lo) / 2 else "bearish")
    return {"symbol": inst["symbol"], "instrument_key": inst["key"], "timeframe": cfg.timeframe,
            "bar_time": bar["Time"].strftime("%Y-%m-%dT%H:%M"), "bar_close": float(bar["Close"]),
            "last_price": float(bar["Close"]), "trend": trend, "fresh_cross": bool(last != 0 and last != prev),
            "range_high": hi, "range_low": lo}


# ─────────────────────────────────────────────────────────────── the plan
def trailing_stop(entry: float, peak: float, stop_pct: float, trail_pct: float) -> tuple[float, bool]:
    """The stop now: the fixed stop below the entry, raised to trail_pct below the highest price since the buy
    once that is higher. Returns (stop, whether the trailing part is the one in force)."""
    fixed = entry * (1 - stop_pct / 100)
    trailed = peak * (1 - trail_pct / 100) if trail_pct > 0 else 0.0
    return (trailed, True) if trailed > fixed else (fixed, False)


@dataclass
class PlanConfig:
    system: str = "ema"               # ema = 9/21 EMA crossover, orb = opening range breakout (plans of different systems run side by side)
    orb_minutes: int = 15             # orb: the opening range is the first N minutes after 09:15
    instruments: list[dict] = field(default_factory=list)   # [{key, symbol}] — segment comes from the key
    timeframe: str = "15m"            # 15m: fewer false crossovers and less cost than 5m
    fast: int = 9
    slow: int = 21
    budget: float = 50_000.0          # most money in positions at any moment
    max_positions: int = 2            # positions open at the same time; each gets budget / max_positions
    max_trades: int = 6              # entries for the whole day
    max_loss: float = 1_000.0         # day loss limit (realised + open): sell everything and stop
    stop_loss_pct: float = 1.0        # shares: % below the buy price
    target_pct: float = 2.0           # shares: % above the buy price (0 = off, exit on the opposite signal)
    option_stop_pct: float = 25.0     # options: % of the premium
    option_target_pct: float = 50.0
    trail_pct: float = 1.0            # shares: trailing stop, % below the highest price since the buy (0 = off)
    option_trail_pct: float = 25.0    # options: trailing stop, % below the highest premium since the buy (0 = off)
    option_offset: int = 0            # 0 = ATM, 1 = one strike out of the money ...
    option_expiry: str = "nearest"
    start_time: str = "09:30"         # first entry (skip the opening volatility)
    last_entry_time: str = "14:30"    # no new entries after this (they would have under an hour to work)
    squareoff_time: str = "15:10"     # sell everything (before the broker's own square-off)

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None, settings: Settings | None = None) -> "PlanConfig":
        names = {f.name for f in fields(cls)}
        c = cls(**{k: v for k, v in (raw or {}).items() if k in names and v is not None and v != ""})
        c.validate(settings)
        return c

    @property
    def per_trade(self) -> float:
        return round(self.budget / self.max_positions, 2)

    def validate(self, settings: Settings | None = None) -> None:
        errs = []
        try:
            self.fast, self.slow, self.max_positions, self.max_trades, self.option_offset, self.orb_minutes = (
                int(self.fast), int(self.slow), int(self.max_positions), int(self.max_trades), int(self.option_offset), int(self.orb_minutes))
            for name in ("budget", "max_loss", "stop_loss_pct", "target_pct", "option_stop_pct", "option_target_pct",
                         "trail_pct", "option_trail_pct"):
                setattr(self, name, float(getattr(self, name)))
        except (TypeError, ValueError):
            raise ValueError("numbers in the plan must be numbers")
        if self.system not in SYSTEMS:
            errs.append(f"system must be one of {', '.join(SYSTEMS)}")
        if not 5 <= self.orb_minutes <= 60:
            errs.append("the opening range must be 5 to 60 minutes")
        if self.timeframe not in AUTOPILOT_TIMEFRAMES:
            errs.append(f"candle timeframe must be one of {', '.join(AUTOPILOT_TIMEFRAMES)}")
        if not (1 <= self.fast < self.slow <= 100):
            errs.append("fast EMA must be smaller than slow EMA (slow at most 100)")
        clean, seen = [], set()
        for x in self.instruments or []:
            key = str((x or {}).get("key") or "").strip()
            if key and key not in seen:
                seen.add(key)
                clean.append({"key": key, "symbol": str(x.get("symbol") or key).upper(), "segment": segment_of(key)})
        self.instruments = clean
        most = settings.autopilot_max_stocks if settings else 0     # 0 = no limit
        if not clean:
            errs.append("pick at least 1 stock or index")
        elif most > 0 and len(clean) > most:
            errs.append(f"pick at most {most} stocks or indices")
        elif len(clean) > MAX_WATCH:
            errs.append(f"pick at most {MAX_WATCH} stocks or indices (one Upstox price request)")
        if self.budget <= 0:
            errs.append("budget must be more than 0")
        if not 1 <= self.max_positions <= 10:
            errs.append("positions at once must be 1 to 10")
        if not 1 <= self.max_trades <= 50:
            errs.append("trades per day must be 1 to 50")
        if self.max_loss <= 0:
            errs.append("the day's loss limit must be more than 0")
        if not 0 < self.stop_loss_pct <= 10:
            errs.append("stop-loss for shares must be between 0 and 10 %")
        if not 0 < self.option_stop_pct <= 80:
            errs.append("stop-loss for options must be between 0 and 80 %")
        if not 0 <= self.trail_pct <= 10:
            errs.append("trailing stop for shares must be 0 (off) to 10 %")
        if not 0 <= self.option_trail_pct <= 80:
            errs.append("trailing stop for options must be 0 (off) to 80 %")
        if self.target_pct < 0 or self.option_target_pct < 0:
            errs.append("targets can't be negative")
        if self.option_expiry not in ("nearest", "next"):
            errs.append("option expiry must be nearest or next")
        try:
            times = [_hm(self.start_time), _hm(self.last_entry_time), _hm(self.squareoff_time)]
            if not (_hm(MARKET_OPEN) <= times[0] < times[1] < times[2] <= (15, 20)):
                errs.append("times must be in order: 09:15 ≤ start < last entry < square-off ≤ 15:20")
        except (ValueError, TypeError):
            errs.append("times must look like 09:30")
        if errs:
            raise ValueError("; ".join(errs))

    def to_dict(self) -> dict:
        return {**asdict(self), "per_trade": self.per_trade}

    def ema(self, inst: dict) -> EmaSettings:
        return EmaSettings.from_dict({"instrument_key": inst["key"], "symbol": inst["symbol"], "timeframe": self.timeframe,
                                      "fast": self.fast, "slow": self.slow, "mode": "long_short"})


# ─────────────────────────────────────────────────────────────── market + broker access
class Market(Protocol):
    def ltp(self, keys: list[str]) -> dict[str, float]: ...
    def signal(self, cfg: PlanConfig, inst: dict, now: datetime) -> dict: ...
    def option_contract(self, underlying_key: str, spot: float, option_type: str, expiry: str, offset: int) -> dict: ...
    def place(self, instrument_key: str, side: str, qty: int, order_type: str, price: float) -> str: ...
    def status(self, order_id: str) -> dict | None: ...
    def cancel(self, order_id: str) -> None: ...
    def funds(self) -> float | None: ...


class UpstoxMarket:
    """Live prices, candles and (live mode) orders through Upstox."""

    def __init__(self, settings: Settings):
        from .upstox import UpstoxClient

        self.s = settings
        self.client = UpstoxClient(settings)

    def ltp(self, keys: list[str]) -> dict[str, float]:
        return self.client.ltp(list(dict.fromkeys(keys))) if keys else {}

    def signal(self, cfg: PlanConfig, inst: dict, now: datetime) -> dict:
        from .ema import CandleSource

        days = 10 if cfg.timeframe == "5m" else 25
        if cfg.system == "orb":
            days = 4
        df = CandleSource(self.s).load(inst["key"], cfg.timeframe, (date.today() - timedelta(days=days)).isoformat(),
                                       date.today().isoformat())
        if cfg.system == "orb":
            return orb_signal(df, cfg, inst, now)
        return EmaSignal(cfg.ema(inst)).evaluate(df, now=now.replace(tzinfo=None))

    def option_contract(self, underlying_key, spot, option_type, expiry, offset) -> dict:
        from .options import OptionChain

        chain = OptionChain(self.client)
        return chain.pick(chain.contracts(underlying_key), spot, option_type, expiry, offset)

    def place(self, instrument_key, side, qty, order_type, price) -> str:
        sdk, api = self.client.connect()
        body = sdk.PlaceOrderV3Request(
            quantity=int(qty), product=Upstox.PRODUCT_INTRADAY, validity=Upstox.VALIDITY_DAY,
            price=float(price) if order_type == Upstox.ORDER_TYPE_LIMIT else 0.0, tag=Upstox.AUTOPILOT_ORDER_TAG,
            instrument_token=instrument_key, order_type=order_type, transaction_type=side, disclosed_quantity=0,
            trigger_price=0.0, is_amo=False, slice=True)
        resp = sdk.OrderApiV3(api).place_order(body)
        return ",".join((resp.data.order_ids if resp and resp.data else None) or [])

    def status(self, order_id: str) -> dict | None:
        from .broker import Broker

        return Broker(self.s).order_status(order_id.split(",")[0])

    def cancel(self, order_id: str) -> None:
        sdk, api = self.client.connect()
        for oid in order_id.split(","):
            sdk.OrderApiV3(api).cancel_order(oid)

    def funds(self) -> float | None:
        from .broker import Broker

        return float(Broker(self.s).overview().get("available_margin") or 0.0)


# ─────────────────────────────────────────────────────────────── the engine
class AutoPilot:
    _lock = Lock()   # one tick (or stop) at a time

    def __init__(self, settings: Settings, repos: Repositories | None = None, market: Market | None = None,
                 notify: Callable[[str, str], None] | None = None):
        from .paper import PaperAccount, TradingMode

        self.s = settings
        self.repos = repos or Repositories.for_schema(settings.db_schema)
        self.market = market or UpstoxMarket(settings)
        self.notify = notify or (lambda title, body: None)
        self.mode = TradingMode.get(self.repos)
        self.paper_cash = PaperAccount(self.repos).cash

    # ---------------------------------------------------------------- reading
    def today(self, now: datetime | None = None) -> dict | None:
        """Today's latest plan: an active one first (newest), else the latest that ended."""
        rows = self.repos.plans.for_date((now or now_ist()).date().isoformat())
        rows = [r for r in rows if r["status"] in ACTIVE_PLAN] or rows
        return self._view(rows[0]) if rows else None

    def _view(self, row: dict) -> dict:
        return {**row, "config": json.loads(row["config"]), "state": json.loads(row.get("state") or "{}")}

    def positions(self, plan_id: int) -> list[dict]:
        return self.repos.options.all(plan_id=plan_id)

    def pnl(self, plan_id: int, ltp: dict[str, float] | None = None) -> dict:
        rows = self.positions(plan_id)
        realised = sum((p.get("pnl") or 0) - (p.get("charges") or 0) for p in rows if p["status"] == OptStatus.CLOSED)
        unrealised, in_use = 0.0, 0.0
        for p in rows:
            if p["status"] not in ACTIVE_POS:
                continue
            entry = float(p.get("entry_price") or p.get("limit_price") or 0)
            in_use += entry * p["qty"]
            price = (ltp or {}).get(p["instrument_key"])
            if price and p["status"] in (OptStatus.OPEN, OptStatus.EXITING) and p.get("entry_price"):
                unrealised += (price - entry) * p["qty"]
        entries = sum(1 for p in rows if p["status"] not in (OptStatus.FAILED, OptStatus.CANCELLED))
        return {"realised": round(realised, 2), "unrealised": round(unrealised, 2), "total": round(realised + unrealised, 2),
                "in_use": round(in_use, 2), "entries": entries,
                "open": sum(1 for p in rows if p["status"] in ACTIVE_POS)}

    def status(self, with_prices: bool = True, now: datetime | None = None) -> dict:
        plan = self.today(now)
        out: dict[str, Any] = {"mode": self.mode, "plan": plan, "positions": [], "events": [], "pnl": None,
                               "limits": {"max_budget": self.s.autopilot_max_budget, "max_stocks": self.s.autopilot_max_stocks,
                                          "timeframes": list(AUTOPILOT_TIMEFRAMES)},
                               "defaults": PlanConfig().to_dict(), "history": self.history(), "plans": [],
                               "systems": SYSTEMS}
        if not plan:
            return out
        rows = self.positions(plan["id"])
        ltp: dict[str, float] = {}
        live = [p["instrument_key"] for p in rows if p["status"] in (OptStatus.OPEN, OptStatus.EXITING)]
        if with_prices and live and self.s.has_upstox_token:
            try:
                ltp = self.market.ltp(live)
            except Exception as exc:
                log.info("[AUTOPILOT] LTP failed: %s", exc)
        for p in rows:
            p["ltp"] = ltp.get(p["instrument_key"])
            if p["ltp"] and p.get("entry_price") and p["status"] in (OptStatus.OPEN, OptStatus.EXITING):
                p["unrealised_pnl"] = round((p["ltp"] - p["entry_price"]) * p["qty"], 2)
        out.update(positions=rows, events=self.repos.plans.events(plan["id"]), pnl=self.pnl(plan["id"], ltp))
        out["plans"] = [self._detail(r, with_prices) for r in self.repos.plans.for_date((now or now_ist()).date().isoformat())
                        if r["status"] in ACTIVE_PLAN]
        if out["plans"] and plan["status"] not in ACTIVE_PLAN:
            out["plan"] = out["plans"][0]["plan"]
        return out

    def _detail(self, row: dict, with_prices: bool = True) -> dict:
        """One plan with its positions, events and P&L (several plans, one per system, can run at once)."""
        plan = self._view(row)
        rows = self.positions(plan["id"])
        ltp: dict[str, float] = {}
        live = [p["instrument_key"] for p in rows if p["status"] in (OptStatus.OPEN, OptStatus.EXITING)]
        if with_prices and live and self.s.has_upstox_token:
            try:
                ltp = self.market.ltp(live)
            except Exception as exc:
                log.info("[AUTOPILOT] LTP failed: %s", exc)
        for p in rows:
            p["ltp"] = ltp.get(p["instrument_key"])
            if p["ltp"] and p.get("entry_price") and p["status"] in (OptStatus.OPEN, OptStatus.EXITING):
                p["unrealised_pnl"] = round((p["ltp"] - p["entry_price"]) * p["qty"], 2)
        return {"plan": plan, "positions": rows, "events": self.repos.plans.events(plan["id"]), "pnl": self.pnl(plan["id"], ltp)}

    def history(self, limit: int = 20) -> list[dict]:
        out = []
        for row in self.repos.plans.recent(limit):
            cfg = json.loads(row["config"])
            pnl = self.pnl(row["id"])
            out.append({"id": row["id"], "date": row["date"], "mode": row["mode"], "status": row["status"],
                        "end_reason": row.get("end_reason"), "budget": cfg.get("budget"),
                        "stocks": [i["symbol"] for i in cfg.get("instruments", [])], "pnl": pnl["realised"],
                        "trades": pnl["entries"]})
        return out

    # ---------------------------------------------------------------- arming (needs a confirmation)
    def preview(self, raw: dict[str, Any], now: datetime | None = None) -> dict:
        cfg = PlanConfig.from_dict(raw, self.s)
        now = now or now_ist()
        paper = self.mode == ORDER_MODE_PAPER
        hm = (now.hour, now.minute)
        active = [r for r in self.repos.plans.for_date(now.date().isoformat())
                  if r["status"] in ACTIVE_PLAN and r.get("system", "ema") == cfg.system]
        checks = [
            Check("Budget cap", cfg.budget <= self.s.autopilot_max_budget, True,
                  f"₹{cfg.budget:,.0f} vs the cap ₹{self.s.autopilot_max_budget:,.0f} (config.yaml autopilot_max_budget)"),
            Check("Loss limit", cfg.max_loss <= cfg.budget * 0.2, True,
                  f"stop for the day after losing ₹{cfg.max_loss:,.0f} ({cfg.max_loss / cfg.budget * 100:.1f}% of the budget; at most 20%)"),
            Check("Upstox connected", self.s.has_upstox_token, True,
                  "logged in — prices and candles come from Upstox" if self.s.has_upstox_token
                  else "connect Upstox first: the autopilot needs live prices and candles"),
            Check(f"One {SYSTEMS[cfg.system]} plan at a time", not active, True,
                  "no other plan of this system is running (other systems can run side by side)" if not active
                  else f"plan #{active[0]['id']} is still {active[0]['status']} — stop it first, or run a different system"),
            Check("Before square-off", hm < _hm(cfg.squareoff_time), True,
                  f"now {now:%H:%M}, square-off {cfg.squareoff_time}"),
        ]
        weekday = now.weekday() < 5
        checks.append(Check("Trading day", weekday, not paper,
                            f"{now:%A}" + ("" if weekday else " — NSE is closed, nothing will happen today")))
        if paper:
            cash = float(self.paper_cash())
            checks.append(Check("Funds available", cfg.budget <= cash, True, f"budget ₹{cfg.budget:,.0f} vs ₹{cash:,.0f} virtual paper cash"))
        else:
            try:
                avail = self.market.funds() or 0.0
                checks.append(Check("Funds available", cfg.budget <= avail, True,
                                    f"budget ₹{cfg.budget:,.0f} vs available ₹{avail:,.0f} in your Upstox account"))
            except Exception as exc:
                checks.append(Check("Funds available", False, True, f"couldn't read funds: {exc.__class__.__name__}"))
        options = [i for i in cfg.instruments if i["segment"] == SEG_OPTION]
        if options:
            checks.append(Check("Index options", cfg.per_trade <= self.s.max_option_order_value, True,
                                f"each option buy ≤ ₹{cfg.per_trade:,.0f} (cap ₹{self.s.max_option_order_value:,.0f}, "
                                f"max {self.s.max_option_lots} lots) for {', '.join(i['symbol'] for i in options)}"))
        if hm >= _hm(cfg.last_entry_time):
            checks.append(Check("Entries today", False, False, f"it's after the last entry time {cfg.last_entry_time}: it will only manage exits"))
        out = [c.to_dict() for c in checks]
        blocked = [c["check"] for c in out if c["blocking"] and not c["ok"]]
        summary = self._summary(cfg, paper)
        preview = {"mode": self.mode, "kind": KIND_ARM, "action": "ARM", "symbol": "AUTOPILOT", "plan": cfg.to_dict(),
                   "checks": out, "blocked_by": blocked, "steps": summary}
        if not blocked:
            preview.update(confirm_token=ConfirmationTokens.issue(preview), expires_in=ConfirmationTokens.TTL)
        return preview

    @staticmethod
    def _summary(cfg: PlanConfig, paper: bool) -> list[str]:
        eq = [i["symbol"] for i in cfg.instruments if i["segment"] == SEG_EQUITY]
        ix = [i["symbol"] for i in cfg.instruments if i["segment"] == SEG_OPTION]
        money = "virtual paper money — nothing is sent to Upstox" if paper else "REAL money — orders go to your Upstox account without asking again"
        steps = [f"Trades by itself with {money}, from {cfg.start_time} to {cfg.squareoff_time} today"]
        if eq:
            signal = (f"a {TIMEFRAMES[cfg.timeframe]['label']} candle closing above the first {cfg.orb_minutes}-minute high" if cfg.system == "orb"
                      else f"a bullish {cfg.fast}/{cfg.slow} EMA crossover of {TIMEFRAMES[cfg.timeframe]['label']} candles")
            steps.append(f"Shares ({len(eq)}): {', '.join(eq)} — buy on {signal}, sell on the opposite signal (long only, intraday)")
        if ix:
            steps.append(f"Index options ({', '.join(ix)}): buy an {'ATM' if not cfg.option_offset else f'{cfg.option_offset}-strike OTM'} "
                         "call on a bullish crossover, a put on a bearish one, and sell the old one when the signal flips")
        steps += [
            f"Up to {cfg.max_positions} positions at once, about ₹{cfg.per_trade:,.0f} each (budget ₹{cfg.budget:,.0f}); at most {cfg.max_trades} trades today",
            f"Stop-loss {cfg.stop_loss_pct:g}% / target {cfg.target_pct:g}% on shares, {cfg.option_stop_pct:g}% / {cfg.option_target_pct:g}% on option premium",
            "Trailing stop: " + ", ".join(x for x in (
                f"shares {cfg.trail_pct:g}% below their high" if cfg.trail_pct else "",
                f"options {cfg.option_trail_pct:g}% below their high" if cfg.option_trail_pct else "") if x) if (cfg.trail_pct or cfg.option_trail_pct)
            else "Trailing stop: off",
            f"No new trades after {cfg.last_entry_time}; everything is sold at {cfg.squareoff_time}",
            f"If today's loss reaches ₹{cfg.max_loss:,.0f}, it sells everything and stops",
            "You can pause it or stop it (sell everything) at any time",
        ]
        return steps

    def arm(self, token: str, now: datetime | None = None) -> dict:
        pv = ConfirmationTokens.redeem(token, KIND_ARM)
        if pv.get("mode") != self.mode:
            raise OrderError(f"The app switched to {self.mode} trading after this preview — check the plan again")
        now = now or now_ist()
        cfg = PlanConfig.from_dict(pv["plan"], self.s)
        if any(r["status"] in ACTIVE_PLAN and r.get("system", "ema") == cfg.system for r in self.repos.plans.for_date(now.date().isoformat())):
            raise OrderError(f"Another {SYSTEMS[cfg.system]} plan is already running today")
        stamp = now.isoformat(timespec="seconds")
        pid = self.repos.plans.add({"date": now.date().isoformat(), "system": cfg.system, "mode": self.mode,
                                    "status": PlanStatus.ARMED, "config": json.dumps(cfg.to_dict()), "state": "{}",
                                    "created_at": stamp})
        self.repos.plans.log(pid, stamp, f"Plan armed ({self.mode}) — budget ₹{cfg.budget:,.0f}, "
                                         f"{len(cfg.instruments)} stocks, {cfg.start_time}–{cfg.squareoff_time}")
        log.warning("[AUTOPILOT] plan %s armed in %s mode", pid, self.mode.upper())
        return self.status(now=now)

    def pause(self, plan_id: int, paused: bool = True) -> dict:
        plan = self._active(plan_id)
        new = PlanStatus.PAUSED if paused else PlanStatus.RUNNING
        self.repos.plans.update(plan["id"], status=new)
        self.repos.plans.log(plan["id"], now_ist().isoformat(timespec="seconds"),
                             "Paused — no new trades; stop-loss, target and square-off still run" if paused else "Resumed")
        return self.status()

    def stop(self, plan_id: int, reason: str = "Stopped by you", now: datetime | None = None) -> dict:
        plan = self._active(plan_id)
        now = now or now_ist()
        with self._lock:
            self._end(self._view(plan), now, PlanStatus.STOPPED, reason)
        return self.status(now=now)

    def _active(self, plan_id: int) -> dict:
        plan = self.repos.plans.get(int(plan_id))
        if not plan:
            raise OrderError("Plan not found")
        if plan["status"] not in ACTIVE_PLAN:
            raise OrderError(f"The plan is already {plan['status']}")
        return plan

    # ---------------------------------------------------------------- the loop
    def tick(self, now: datetime | None = None) -> list[str]:
        """Run every active plan once. Returns what happened (also written to the plan's log)."""
        now = now or now_ist()
        done: list[str] = []
        with self._lock:
            for row in self.repos.plans.recent(10):
                if row["status"] not in ACTIVE_PLAN:
                    continue
                plan = self._view(row)
                if plan["date"] < now.date().isoformat():     # a plan from an earlier day: close the books on it
                    self._end(plan, now, PlanStatus.DONE, "The trading day ended")
                    continue
                if plan["date"] == now.date().isoformat():
                    try:
                        done += self._run(plan, now)
                    except Exception as exc:
                        log.exception("[AUTOPILOT] plan %s tick failed", plan["id"])
                        self._event(plan, now, f"Check failed: {exc.__class__.__name__}: {exc}", "error", once=f"err:{exc}")
        return done

    def _event(self, plan: dict, now: datetime, message: str, level: str = "info", symbol: str | None = None,
               once: str | None = None) -> None:
        """Log an event (once=key: only the first time today, for repeating warnings)."""
        if once:
            seen = plan["state"].setdefault("once", [])
            if once in seen:
                return
            seen.append(once)
            self._save(plan)
        self.repos.plans.log(plan["id"], now.isoformat(timespec="seconds"), message, level, symbol)

    def _save(self, plan: dict) -> None:
        self.repos.plans.update(plan["id"], state=json.dumps(plan["state"]))

    def _run(self, plan: dict, now: datetime) -> list[str]:
        cfg = PlanConfig.from_dict(plan["config"], self.s)
        hm = (now.hour, now.minute)
        if now.weekday() >= 5 or hm < _hm(cfg.start_time):
            return []
        paper = plan["mode"] == ORDER_MODE_PAPER
        if not self.s.has_upstox_token:
            self._event(plan, now, "Upstox isn't connected — the autopilot is waiting (connect Upstox to start)", "warn",
                        once="no-token")
            return []
        if plan["status"] == PlanStatus.ARMED:
            self.repos.plans.update(plan["id"], status=PlanStatus.RUNNING)
            plan["status"] = PlanStatus.RUNNING
            self._event(plan, now, "Started — watching " + ", ".join(i["symbol"] for i in cfg.instruments))
        if not paper:
            self._sync(plan, now)
        if plan["state"].get("ending"):          # stopping: finish the sells, then close the plan
            self._end(plan, now, plan["state"]["ending"], plan.get("end_reason") or "Stopping")
            return []

        rows = [p for p in self.positions(plan["id"]) if p["status"] in ACTIVE_POS]
        keys = [p["instrument_key"] for p in rows]
        ltp = self.market.ltp(keys) if keys else {}
        actions: list[str] = []

        # 1. stop-loss / target / exits that didn't go through yet
        for p in rows:
            if p["status"] != OptStatus.OPEN:
                continue
            price, entry = ltp.get(p["instrument_key"]), float(p.get("entry_price") or 0)
            if not price or not entry:
                continue
            equity = p["segment"] == SEG_EQUITY
            sl, tgt = (cfg.stop_loss_pct, cfg.target_pct) if equity else (cfg.option_stop_pct, cfg.option_target_pct)
            trail = cfg.trail_pct if equity else cfg.option_trail_pct
            peak = max(float(p.get("peak") or entry), price)
            if peak != p.get("peak"):
                self.repos.options.update(p["id"], peak=peak)
            stop, trailing = trailing_stop(entry, peak, sl, trail)
            reason = p.get("exit_wanted")
            if not reason and price <= stop:
                reason = (f"Trailing stop ({trail:g}% below the high {peak:,.2f})" if trailing else f"Stop-loss ({sl:g}%)")
            elif not reason and tgt and price >= entry * (1 + tgt / 100):
                reason = f"Target ({tgt:g}%)"
            if reason:
                actions.append(self._exit(plan, p, price, reason, now))

        # 2. the day's loss limit, then the square-off time
        pnl = self.pnl(plan["id"], ltp)
        if pnl["total"] <= -cfg.max_loss:
            self._end(plan, now, PlanStatus.STOPPED, f"Loss limit reached (₹{pnl['total']:,.0f})", ltp)
            return actions + ["loss limit"]
        if hm >= _hm(cfg.squareoff_time):
            self._end(plan, now, PlanStatus.DONE, f"Square-off time {cfg.squareoff_time}", ltp)
            return actions + ["square-off"]

        # 3. signals on newly closed candles
        expected = self._last_closed_bar(now, cfg.timeframe)
        seen = plan["state"].setdefault("seen", {})
        for inst in cfg.instruments:
            if expected and seen.get(inst["key"]) == expected:
                continue
            try:
                sig = self.market.signal(cfg, inst, now)
            except Exception as exc:
                if "not complete yet" in str(exc):      # orb: still inside the opening range
                    continue
                self._event(plan, now, f"No signal for {inst['symbol']}: {exc}", "warn", inst["symbol"],
                            once=f"sig:{inst['key']}:{expected}")
                continue
            if seen.get(inst["key"]) == sig["bar_time"]:
                continue
            seen[inst["key"]] = sig["bar_time"]
            self._save(plan)
            if sig.get("fresh_cross"):
                what = (f"breakout {'above' if sig['trend'] == 'bullish' else 'below'} the opening range "
                        f"({sig['range_low']:,.2f}–{sig['range_high']:,.2f})") if cfg.system == "orb" else f"{sig['trend']} {cfg.fast}/{cfg.slow} EMA crossover"
                self._event(plan, now, f"{what[0].upper() + what[1:]} on the {sig['bar_time'][11:]} candle at {sig['bar_close']:,.2f}",
                            "info", inst["symbol"])
                actions += self._on_signal(plan, cfg, inst, sig, now)
        return [a for a in actions if a]

    @staticmethod
    def _last_closed_bar(now: datetime, timeframe: str) -> str | None:
        """Start time of the last candle that has closed, like the signal's bar_time ('2026-12-07T10:05')."""
        step = TIMEFRAMES[timeframe]["interval"]
        open_ = now.replace(hour=9, minute=15, second=0, microsecond=0)
        n = int((now - open_).total_seconds() // (step * 60))
        if n < 1:
            return None
        return (open_ + timedelta(minutes=step * (n - 1))).strftime("%Y-%m-%dT%H:%M")

    def _on_signal(self, plan: dict, cfg: PlanConfig, inst: dict, sig: dict, now: datetime) -> list[str]:
        bull = sig["trend"] == "bullish"
        mine = [p for p in self.positions(plan["id"]) if p["instrument_key"] == inst["key"] or p.get("underlying") == inst["symbol"]]
        mine = [p for p in mine if p["status"] in ACTIVE_POS]
        out = []
        if inst["segment"] == SEG_EQUITY:
            if not bull:
                for p in mine:
                    if p["status"] == OptStatus.OPEN:
                        out.append(self._exit(plan, p, None, "Bearish crossover", now))
                return out
            if mine:
                return out
            return [self._enter(plan, cfg, inst, sig, now)]
        want = "CE" if bull else "PE"
        for p in mine:
            if p["status"] == OptStatus.OPEN and p.get("option_type") != want:
                out.append(self._exit(plan, p, None, f"Signal turned {sig['trend']}", now))
        if not any(p.get("option_type") == want for p in mine):
            out.append(self._enter(plan, cfg, inst, sig, now, want))
        return out

    # ---------------------------------------------------------------- entries & exits
    def _can_enter(self, plan: dict, cfg: PlanConfig, now: datetime, cost: float) -> str | None:
        if plan["status"] != PlanStatus.RUNNING:
            return "the plan is paused"
        if (now.hour, now.minute) >= _hm(cfg.last_entry_time):
            return f"it's after the last entry time {cfg.last_entry_time}"
        pnl = self.pnl(plan["id"])
        if pnl["entries"] >= cfg.max_trades:
            return f"all {cfg.max_trades} trades for today are used"
        if pnl["open"] >= cfg.max_positions:
            return f"{cfg.max_positions} positions are already open"
        if pnl["in_use"] + cost > cfg.budget + 0.01:
            return f"only ₹{cfg.budget - pnl['in_use']:,.0f} of the budget is free"
        return None

    def _enter(self, plan: dict, cfg: PlanConfig, inst: dict, sig: dict, now: datetime, option_type: str | None = None) -> str:
        paper = plan["mode"] == ORDER_MODE_PAPER
        if inst["segment"] == SEG_EQUITY:
            price = self.market.ltp([inst["key"]]).get(inst["key"]) or sig["last_price"]
            qty = int(cfg.per_trade // price)
            if qty < 1:
                self._event(plan, now, f"Skipped: one share costs ₹{price:,.2f}, more than ₹{cfg.per_trade:,.0f} per trade", "warn", inst["symbol"])
                return ""
            contract = {"instrument_key": inst["key"], "trading_symbol": inst["symbol"], "lot_size": 1, "tick_size": 0.05}
            lots, order_type, limit = None, Upstox.ORDER_TYPE_MARKET, round(price, 2)
        else:
            contract = self.market.option_contract(inst["key"], sig["last_price"], option_type, cfg.option_expiry, cfg.option_offset)
            price = self.market.ltp([contract["instrument_key"]]).get(contract["instrument_key"])
            if not price:
                self._event(plan, now, f"Skipped: no live price for {contract['trading_symbol']}", "warn", inst["symbol"])
                return ""
            limit = tick_round(price * 1.01, contract["tick_size"], up=True)
            lots = min(int(cfg.per_trade // (limit * contract["lot_size"])), self.s.max_option_lots)
            if lots < 1:
                self._event(plan, now, f"Skipped: one lot of {contract['trading_symbol']} costs ₹{limit * contract['lot_size']:,.0f}, "
                                       f"more than ₹{cfg.per_trade:,.0f} per trade", "warn", inst["symbol"])
                return ""
            qty, order_type = lots * contract["lot_size"], Upstox.ORDER_TYPE_LIMIT
        cost = round(limit * qty, 2)
        why_not = self._can_enter(plan, cfg, now, cost)
        if why_not:
            self._event(plan, now, f"Buy signal not taken: {why_not}", "info", inst["symbol"])
            return ""
        stamp = now.isoformat(timespec="seconds")
        symbol = contract["trading_symbol"]
        row = {"time": stamp, "mode": plan["mode"], "strategy": cfg.system, "action": Side.BUY, "symbol": symbol, "qty": qty,
               "price": limit, "value": cost}
        pos = {"strategy": cfg.system, "mode": plan["mode"], "plan_id": plan["id"], "segment": inst["segment"],
               "underlying": inst["symbol"], "instrument_key": contract["instrument_key"], "trading_symbol": symbol,
               "option_type": option_type, "strike": contract.get("strike"), "expiry": contract.get("expiry"),
               "lot_size": contract["lot_size"], "lots": lots, "qty": qty, "product": Upstox.PRODUCT_INTRADAY,
               "signal": sig["trend"], "signal_time": sig["bar_time"], "limit_price": limit, "created_at": stamp, "updated_at": stamp}
        if paper:
            from .paper import PaperExecutor

            fill = PaperExecutor().fill(Side.BUY, qty, price)
            row.update(status=OrderLogStatus.PAPER_FILLED, order_id=fill["order_id"], price=price, value=round(price * qty, 2),
                       message=f"autopilot: {fill['message']}")
            pos.update(entry_price=price, entry_order_id=fill["order_id"], status=OptStatus.OPEN, opened_at=stamp,
                       note="autopilot (paper): bought")
        else:
            try:
                oid = self.market.place(contract["instrument_key"], Side.BUY, qty, order_type, limit)
            except Exception as exc:
                row.update(status=OrderLogStatus.FAILED,
                           message=f"autopilot: {exc.__class__.__name__}: {getattr(exc, 'body', None) or exc}"[:Limits.ORDER_MESSAGE_MAX])
                self.repos.orders.add(row)
                self._event(plan, now, f"Buy {qty} {symbol} failed: {row['message']}", "error", inst["symbol"])
                return ""
            row.update(status=OrderLogStatus.BUY_PLACED, order_id=oid,
                       message=f"autopilot: {order_type.lower()} buy {qty}" + (f" @ ₹{limit:,.2f}" if order_type == Upstox.ORDER_TYPE_LIMIT else ""))
            pos.update(entry_order_id=oid, status=OptStatus.PENDING, note="autopilot: buy sent")
        pos["entry_order_row"] = self.repos.orders.add(row)
        self.repos.options.add(pos)
        text = f"Bought {qty} {symbol} at ~₹{price:,.2f} (₹{price * qty:,.0f})"
        self._event(plan, now, text, "trade", inst["symbol"])
        self.notify(f"Autopilot{' (paper)' if paper else ''}: BUY {symbol}", text)
        return text

    def _exit(self, plan: dict, p: dict, price: float | None, reason: str, now: datetime) -> str:
        paper = plan["mode"] == ORDER_MODE_PAPER
        stamp = now.isoformat(timespec="seconds")
        if price is None:
            price = self.market.ltp([p["instrument_key"]]).get(p["instrument_key"])
        if not price:
            self.repos.options.update(p["id"], exit_wanted=reason)
            self._event(plan, now, f"Wanted to sell {p['trading_symbol']} ({reason}) but there is no live price — retrying", "warn",
                        p.get("underlying"))
            return ""
        equity = p["segment"] == SEG_EQUITY
        order_type = Upstox.ORDER_TYPE_MARKET if equity else Upstox.ORDER_TYPE_LIMIT
        limit = round(price, 2) if equity else tick_round(price * 0.98, 0.05, up=False)
        row = {"time": stamp, "mode": plan["mode"], "strategy": plan.get("system") or "ema", "action": Side.SELL, "symbol": p["trading_symbol"],
               "qty": p["qty"], "price": limit, "value": round(limit * p["qty"], 2)}
        if paper:
            from .paper import PaperExecutor

            fill = PaperExecutor().fill(Side.SELL, p["qty"], price)
            row.update(status=OrderLogStatus.PAPER_FILLED, order_id=fill["order_id"], price=price, value=round(price * p["qty"], 2),
                       message=f"autopilot: {fill['message']} — {reason}")
            order_row = self.repos.orders.add(row)
            self.repos.options.update(p["id"], exit_order_id=fill["order_id"], exit_order_row=order_row, exit_wanted=reason)
            self._close(p, price, reason, stamp)
        else:
            try:
                oid = self.market.place(p["instrument_key"], Side.SELL, p["qty"], order_type, limit)
            except Exception as exc:
                row.update(status=OrderLogStatus.FAILED,
                           message=f"autopilot: {exc.__class__.__name__}: {getattr(exc, 'body', None) or exc}"[:Limits.ORDER_MESSAGE_MAX])
                self.repos.orders.add(row)
                self.repos.options.update(p["id"], exit_wanted=reason)
                self._event(plan, now, f"Sell {p['trading_symbol']} failed ({row['message']}) — retrying", "error", p.get("underlying"))
                return ""
            row.update(status=OrderLogStatus.SELL_PLACED, order_id=oid, message=f"autopilot: {order_type.lower()} sell — {reason}")
            order_row = self.repos.orders.add(row)
            self.repos.options.update(p["id"], status=OptStatus.EXITING, exit_order_id=oid, exit_order_row=order_row,
                                      exit_wanted=reason, updated_at=stamp)
        entry = float(p.get("entry_price") or 0)
        text = f"Sold {p['qty']} {p['trading_symbol']} at ~₹{price:,.2f} — {reason} (≈ ₹{(price - entry) * p['qty']:,.0f} before charges)"
        self._event(plan, now, text, "trade", p.get("underlying"))
        self.notify(f"Autopilot{' (paper)' if paper else ''}: SELL {p['trading_symbol']}", text)
        return text

    def _close(self, p: dict, exit_price: float, reason: str, stamp: str) -> None:
        entry = float(p.get("entry_price") or p.get("limit_price") or 0)
        self.repos.options.update(p["id"], status=OptStatus.CLOSED, exit_price=exit_price, closed_at=stamp, updated_at=stamp,
                                  pnl=round((exit_price - entry) * p["qty"], 2), note=f"autopilot: {reason}",
                                  charges=charges_for(p.get("segment") or SEG_OPTION, entry * p["qty"], exit_price * p["qty"]))

    def _sync(self, plan: dict, now: datetime) -> None:
        """Live: fills of pending buys / sells; unfilled orders are cancelled (buys) or sent again (sells)."""
        stamp = now.isoformat(timespec="seconds")
        for p in self.positions(plan["id"]):
            if p["status"] == OptStatus.PENDING and p.get("entry_order_id"):
                st = self.market.status(p["entry_order_id"]) or {}
                s = str(st.get("status") or "").lower()
                age = (now - datetime.fromisoformat(p["created_at"])).total_seconds()
                if s == Upstox.ORDER_COMPLETE:
                    self.repos.options.update(p["id"], status=OptStatus.OPEN, entry_price=float(st["avg_price"]), opened_at=stamp,
                                              updated_at=stamp, note="autopilot: bought")
                elif s in (Upstox.ORDER_REJECTED, Upstox.ORDER_CANCELLED):
                    self.repos.options.update(p["id"], status=OptStatus.FAILED if s == Upstox.ORDER_REJECTED else OptStatus.CANCELLED,
                                              note=f"autopilot: buy {s} {st.get('message') or ''}".strip(), updated_at=stamp)
                    self._event(plan, now, f"Buy {p['trading_symbol']} {s}: {st.get('message') or ''}", "warn", p.get("underlying"))
                elif age > PENDING_BUY_SECONDS:
                    try:
                        self.market.cancel(p["entry_order_id"])
                        self._event(plan, now, f"Buy {p['trading_symbol']} not filled in {PENDING_BUY_SECONDS // 60} min — cancelling",
                                    "warn", p.get("underlying"), once=f"cancel:{p['id']}")
                    except Exception as exc:
                        log.info("[AUTOPILOT] cancel failed: %s", exc)
            elif p["status"] == OptStatus.EXITING and p.get("exit_order_id"):
                st = self.market.status(p["exit_order_id"]) or {}
                s = str(st.get("status") or "").lower()
                age = (now - datetime.fromisoformat(p.get("updated_at") or p["created_at"])).total_seconds()
                if s == Upstox.ORDER_COMPLETE:
                    self._close(p, float(st["avg_price"]), p.get("exit_wanted") or "sold", stamp)
                elif s in (Upstox.ORDER_REJECTED, Upstox.ORDER_CANCELLED) or age > PENDING_EXIT_SECONDS:
                    if s not in (Upstox.ORDER_REJECTED, Upstox.ORDER_CANCELLED):
                        try:
                            self.market.cancel(p["exit_order_id"])
                        except Exception as exc:
                            log.info("[AUTOPILOT] cancel failed: %s", exc)
                    # back to OPEN with exit_wanted set: the next step sells it again at the new price
                    self.repos.options.update(p["id"], status=OptStatus.OPEN, updated_at=stamp)

    def _end(self, plan: dict, now: datetime, status: str, reason: str, ltp: dict[str, float] | None = None) -> None:
        """Sell everything the plan holds, cancel pending buys, and close the plan."""
        rows = [p for p in self.positions(plan["id"]) if p["status"] in ACTIVE_POS]
        paper = plan["mode"] == ORDER_MODE_PAPER
        if rows and not paper and self.s.has_upstox_token:
            try:
                self._sync(plan, now)
                rows = [p for p in self.positions(plan["id"]) if p["status"] in ACTIVE_POS]
            except Exception as exc:
                log.info("[AUTOPILOT] sync before stop failed: %s", exc)
        try:
            prices = ltp if ltp is not None else (self.market.ltp([p["instrument_key"] for p in rows]) if rows else {})
        except Exception:
            prices = {}
        for p in rows:
            if p["status"] == OptStatus.PENDING:
                if not paper and p.get("entry_order_id"):
                    try:
                        self.market.cancel(p["entry_order_id"])
                    except Exception as exc:
                        log.info("[AUTOPILOT] cancel failed: %s", exc)
                self.repos.options.update(p["id"], status=OptStatus.CANCELLED, note=f"autopilot: {reason}")
            elif p["status"] == OptStatus.OPEN:
                try:
                    self._exit(plan, p, prices.get(p["instrument_key"]), reason, now)
                except Exception as exc:
                    self._event(plan, now, f"Couldn't sell {p['trading_symbol']}: {exc}", "error", p.get("underlying"))
        still = [p for p in self.positions(plan["id"]) if p["status"] in ACTIVE_POS]
        stamp = now.isoformat(timespec="seconds")
        if still and not paper:
            # live sells are on their way: keep the plan alive (paused) so the next ticks finish them
            self.repos.plans.update(plan["id"], status=PlanStatus.PAUSED, end_reason=reason)
            self._event(plan, now, f"{reason} — selling {len(still)} position(s), then the plan ends", "warn", once=f"end:{reason}")
            plan["state"]["ending"] = status
            self._save(plan)
            return
        final = plan["state"].get("ending") or status
        self.repos.plans.update(plan["id"], status=final, ended_at=stamp, end_reason=plan.get("end_reason") or reason)
        pnl = self.pnl(plan["id"])
        self._event(plan, now, f"Plan {final}: {reason}. Day P&L ₹{pnl['realised']:,.2f} after estimated charges, "
                               f"{pnl['entries']} trades")
        self.notify(f"Autopilot{' (paper)' if paper else ''} {final}", f"{reason} · P&L ₹{pnl['realised']:,.0f}")
