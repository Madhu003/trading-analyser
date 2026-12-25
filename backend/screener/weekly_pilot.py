"""
52-week breakout — weekly automated plan.

You confirm a plan once (budget, ₹ per stock, max stocks, loss limit). From then on, once a week (the first
market tick of each week, from 09:30 IST) it runs the NIFTY 100 scan and buys the fresh 52-week breakouts it
does not hold yet, through the same order path as a manual order (OrderService: same checks, same Upstox GTT
stop-loss + target in live mode, virtual fills in paper mode). It stops buying at the budget, the max stocks
or the loss limit. Pause, resume, or stop & sell everything it bought at any time.

The trading mode (live / paper) is fixed when the plan is confirmed. If the app's mode changes later the plan
pauses itself instead of trading in the other mode.
"""
from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, Callable

from .constants import LOGGER_NAME, ORDER_MODE_PAPER, Side, ToolStatus
from .orders import Check, ConfirmationTokens, OrderError, OrderService, now_ist
from .repositories import Repositories
from .settings import Settings

log = logging.getLogger(LOGGER_NAME)

PLAN_KEY = "weekly_52w_plan"
KIND = "weekly_52w_plan"
MAX_EVENTS = 200
START_HM, END_HM = (9, 30), (15, 0)


@dataclass
class WeeklyConfig:
    budget: float = 50_000           # most it may have invested at once
    per_stock: float = 5_000         # ₹ per new stock
    max_stocks: int = 10             # most open positions at once
    max_loss: float = 5_000          # stop buying once realised + open loss reaches this

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None, settings: Settings) -> "WeeklyConfig":
        raw = raw or {}
        cfg = cls(per_stock=float(raw.get("per_stock") or settings.capital_per_stock))
        for k in ("budget", "max_loss"):
            if raw.get(k) not in (None, ""):
                setattr(cfg, k, float(raw[k]))
        if raw.get("max_stocks") not in (None, ""):
            cfg.max_stocks = int(raw["max_stocks"])
        return cfg

    def errors(self) -> list[str]:
        e = []
        if not 500 <= self.per_stock <= 10_00_000:
            e.append("₹ per stock must be between ₹500 and ₹10,00,000")
        if self.budget < self.per_stock:
            e.append("Budget must be at least ₹ per stock")
        if not 1 <= self.max_stocks <= 100:
            e.append("Max stocks must be 1–100")
        if self.max_loss <= 0:
            e.append("Loss limit must be above ₹0")
        return e


class WeeklyPilot:
    def __init__(self, settings: Settings, repos: Repositories | None = None,
                 notify: Callable[[str, str], None] | None = None, orders: OrderService | None = None):
        from .paper import TradingMode

        self.s = settings
        self.repos = repos or Repositories.for_schema(settings.db_schema)
        self.notify = notify or (lambda title, body: None)
        self._orders = orders
        self.mode = TradingMode.get(self.repos)

    @property
    def orders(self) -> OrderService:
        if self._orders is None:
            self._orders = OrderService(self.s)
        return self._orders

    # ------------------------------------------------------------ storage
    def plan(self) -> dict | None:
        raw, _ = self.repos.kv.get(PLAN_KEY)
        return json.loads(raw) if raw else None

    def _save(self, plan: dict) -> None:
        plan["events"] = plan.get("events", [])[:MAX_EVENTS]
        self.repos.kv.set(PLAN_KEY, json.dumps(plan))

    def _event(self, plan: dict, message: str, level: str = "info", symbol: str | None = None) -> None:
        plan.setdefault("events", []).insert(0, {"time": now_ist().isoformat(timespec="seconds"), "level": level,
                                                 "message": message, "symbol": symbol})
        log.info("[52W PLAN] %s", message)

    # ------------------------------------------------------------ positions & money
    def _positions(self, plan: dict) -> list[dict]:
        ids = set(plan.get("position_ids") or [])
        return [p for p in self.repos.tool_positions.all(plan["mode"]) if p["id"] in ids]

    def _money(self, plan: dict) -> dict:
        rows = self._positions(plan)
        open_rows = [p for p in rows if p["status"] not in (ToolStatus.CLOSED, ToolStatus.CANCELLED, "FAILED")]
        invested = sum(float(p.get("fill_price") or p.get("plan_price") or 0) * int(p.get("qty") or 0) for p in open_rows)
        realised = sum(float(p.get("pnl") or 0) for p in rows if p["status"] == ToolStatus.CLOSED)
        return {"open": len(open_rows), "invested": round(invested, 2), "realised": round(realised, 2),
                "open_symbols": sorted({p["symbol"] for p in open_rows})}

    def status(self) -> dict:
        plan = self.plan()
        if not plan:
            return {"plan": None, "mode": self.mode}
        return {"plan": {k: v for k, v in plan.items() if k != "events"}, "events": plan.get("events", [])[:50],
                "money": self._money(plan), "positions": self._positions(plan), "mode": self.mode}

    # ------------------------------------------------------------ preview → confirm → arm
    def preview(self, raw: dict[str, Any]) -> dict:
        cfg = WeeklyConfig.from_dict(raw, self.s)
        paper = self.mode == ORDER_MODE_PAPER
        current = self.plan()
        checks = [Check("Plan values", not cfg.errors(), True, "; ".join(cfg.errors()) or "ok"),
                  Check("No other plan running", not current or current["status"] == "stopped", True,
                        "stop the current weekly plan first" if current and current["status"] != "stopped" else "ok")]
        if paper:
            from .paper import PaperAccount

            cash = float(PaperAccount(self.repos).cash())
            checks.append(Check("Funds", cfg.budget <= cash, True, f"budget ₹{cfg.budget:,.0f} vs ₹{cash:,.0f} virtual paper cash"))
        else:
            checks.append(Check("Upstox connected", self.s.has_upstox_token, True,
                                "logged in" if self.s.has_upstox_token else "connect Upstox first"))
            if self.s.has_upstox_token:
                f = self.orders.guardrails.funds(cfg.per_stock)
                checks.append(Check("Funds for the first buy", f.ok, False, f.detail))
        money = "virtual paper money — nothing is sent to Upstox" if paper else \
            "REAL money — delivery orders go to your Upstox account without asking again"
        summary = [
            f"Every week (first market tick from 09:30 IST) it scans NIFTY 100 and buys fresh 52-week breakouts — {money}",
            f"₹{cfg.per_stock:,.0f} per stock, at most {cfg.max_stocks} stocks and ₹{cfg.budget:,.0f} invested at once",
            f"Each buy gets a stop-loss −{self.s.stop_loss_pct:g}% that trails (it moves up with the price, staying the same distance "
            f"below its high) and a target +{self.s.target_pct:g}%"
            + ("" if paper else " as an Upstox GTT"),
            f"Stops buying if the plan's loss reaches ₹{cfg.max_loss:,.0f}; first scan runs on the next market tick",
            "Pause, or stop & sell everything it bought, any time",
        ]
        out = [c.to_dict() for c in checks]
        blocked = [c["check"] for c in out if c["blocking"] and not c["ok"]]
        pv = {"kind": KIND, "mode": self.mode, "action": "PLAN", "symbol": "NIFTY100", "plan": asdict(cfg),
              "checks": out, "blocked_by": blocked, "summary": summary}
        if not blocked:
            pv.update(confirm_token=ConfirmationTokens.issue(pv), expires_in=ConfirmationTokens.TTL)
        return pv

    def arm(self, token: str) -> dict:
        pv = ConfirmationTokens.redeem(token, KIND)
        if pv["mode"] != self.mode:
            raise OrderError(f"The app switched to {self.mode} trading after this preview — preview the plan again")
        current = self.plan()
        if current and current["status"] != "stopped":
            raise OrderError("A weekly plan is already running — stop it first")
        plan = {"id": int(now_ist().timestamp()), "mode": pv["mode"], "config": pv["plan"], "status": "active",
                "armed_at": now_ist().isoformat(timespec="seconds"), "last_scan_week": None, "position_ids": [], "events": []}
        self._event(plan, f"Plan confirmed ({'paper' if pv['mode'] == ORDER_MODE_PAPER else 'REAL money'}) — "
                          f"first scan on the next market tick", "trade")
        self._save(plan)
        return self.status()

    def pause(self, paused: bool = True) -> dict:
        plan = self._active()
        plan["status"] = "paused" if paused else "active"
        self._event(plan, "Paused — no new buys (stop-losses and targets stay)" if paused else "Resumed")
        self._save(plan)
        return self.status()

    def stop(self, sell_all: bool = True) -> dict:
        plan = self._active()
        plan["status"] = "stopped"
        self._event(plan, "Stopped by you" + (" — selling what it bought" if sell_all else ""), "trade")
        if sell_all:
            for p in self._positions(plan):
                if p["status"] != ToolStatus.OPEN:
                    continue
                try:
                    pv = self.orders.preview(Side.SELL, p["symbol"])
                    if pv.get("blocked_by"):
                        self._event(plan, f"Couldn't sell {p['symbol']}: {', '.join(pv['blocked_by'])}", "error", p["symbol"])
                        continue
                    self.orders.place(pv["confirm_token"])
                    self._event(plan, f"SELL {p['qty']} {p['symbol']} (plan stopped)", "trade", p["symbol"])
                except Exception as exc:
                    self._event(plan, f"Couldn't sell {p['symbol']}: {exc}", "error", p["symbol"])
        self._save(plan)
        return self.status()

    def _active(self) -> dict:
        plan = self.plan()
        if not plan or plan["status"] == "stopped":
            raise OrderError("No weekly plan is running")
        return plan

    # ------------------------------------------------------------ the scheduler tick
    def tick(self, now: datetime | None = None) -> list[str]:
        plan = self.plan()
        if not plan or plan["status"] == "stopped":
            return []
        now = now or now_ist()
        done: list[str] = []
        if plan["mode"] == ORDER_MODE_PAPER:
            done += self._paper_exits(plan)
        if plan["status"] != "active":
            if done:
                self._save(plan)
            return done
        if plan["mode"] != self.mode:
            plan["status"] = "paused"
            self._event(plan, f"Paused: the app is now in {self.mode} mode but this plan is {plan['mode']}", "error")
            self._save(plan)
            return ["paused"]
        week = "%d-W%02d" % now.isocalendar()[:2]
        in_hours = now.weekday() < 5 and START_HM <= (now.hour, now.minute) < END_HM
        if in_hours and plan.get("last_scan_week") != week:
            plan["last_scan_week"] = week
            self._save(plan)   # claim the week first: a crash mid-scan must never buy twice
            done += self._weekly_buys(plan, now)
        self._save(plan)
        return done

    def _paper_exits(self, plan: dict) -> list[str]:
        from .paper import PaperBook
        from .universe import Universe

        open_rows = [p for p in self._positions(plan) if p["status"] == ToolStatus.OPEN]
        if not open_rows or not self.s.has_upstox_token:
            return []
        uni = Universe(self.s, self.repos)
        keys = {s.upstox_key: s.symbol for s in (uni.get(p["symbol"]) for p in open_rows) if s}
        try:
            by_key = self.orders.client.ltp(list(keys))
        except Exception as exc:
            log.info("[52W PLAN] paper LTP failed: %s", exc)
            return []
        out = []
        for ch in PaperBook(self.repos).check_exits({keys[k]: v for k, v in by_key.items() if k in keys}):
            if ch["id"] in plan.get("position_ids", []):
                self._event(plan, f"{ch['symbol']} closed: {ch['reason']} (P&L ₹{ch['pnl']:,.2f})", "trade", ch["symbol"])
                self.notify(f"52W plan (paper): {ch['symbol']} {ch['reason']}", f"P&L ₹{ch['pnl']:,.2f}")
                out.append(f"exit {ch['symbol']}")
        return out

    def _scan(self) -> list[dict]:
        from .pipeline import ScreenerPipeline

        return ScreenerPipeline(self.s).run(verbose=False).get("signals") or []

    def _weekly_buys(self, plan: dict, now: datetime) -> list[str]:
        cfg = WeeklyConfig(**plan["config"])
        try:
            signals = self._scan()
        except Exception as exc:
            self._event(plan, f"Weekly scan failed: {exc}", "error")
            return []
        fresh = [s for s in signals if s.get("fresh_breakout")]
        self._event(plan, f"Weekly scan: {len(fresh)} fresh breakout(s) of {len(signals)} at a 52-week high")
        money = self._money(plan)
        if money["realised"] <= -cfg.max_loss:
            self._event(plan, f"Loss limit reached (₹{-money['realised']:,.0f}) — no new buys", "error")
            return []
        held = set(money["open_symbols"]) | {p["symbol"] for p in self.orders.tool.active()} if fresh else set()
        bought, open_n, invested = [], money["open"], money["invested"]
        for sig in sorted(fresh, key=lambda s: -(s.get("pct_vs_52w_high") or 0)):
            sym = sig["symbol"]
            if sym in held:
                continue
            if open_n >= cfg.max_stocks:
                self._event(plan, f"Max {cfg.max_stocks} stocks held — skipping the rest")
                break
            price = float(sig.get("price") or 0)
            qty = int(cfg.per_stock // price) if price > 0 else 0
            if qty < 1:
                self._event(plan, f"Skip {sym}: one share (₹{price:,.0f}) costs more than ₹{cfg.per_stock:,.0f}", "info", sym)
                continue
            if invested + qty * price > cfg.budget + 1e-6:
                self._event(plan, f"Budget ₹{cfg.budget:,.0f} reached — skipping the rest")
                break
            try:
                pv = self.orders.preview(Side.BUY, sym, qty)
                if pv.get("blocked_by"):
                    self._event(plan, f"Skip {sym}: {', '.join(pv['blocked_by'])}", "error", sym)
                    continue
                row = self.orders.place(pv["confirm_token"])
            except Exception as exc:
                self._event(plan, f"BUY {sym} failed: {exc}", "error", sym)
                continue
            if row.get("tool_position_id"):
                plan.setdefault("position_ids", []).append(row["tool_position_id"])
            open_n += 1
            invested += qty * float(row.get("price") or price)
            text = f"BUY {qty} {sym} at ~₹{float(row.get('price') or price):,.2f}"
            self._event(plan, text, "trade", sym)
            self.notify(f"52W plan{' (paper)' if plan['mode'] == ORDER_MODE_PAPER else ''}: BUY {sym}", text)
            bought.append(sym)
        if not bought:
            self._event(plan, "No new buys this week")
        return [f"buy {s}" for s in bought]
