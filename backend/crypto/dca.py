"""
DCA (dollar-cost averaging): buy a fixed ₹ amount of each coin on a schedule, whatever the price.

Mudrex's API trades futures only (no spot buying), and a futures position would clash with the trading bot and
carry funding costs, so the DCA here is a TRACKED plan: each scheduled buy is recorded at the live Mudrex price
(units, average cost, value, profit) and you get a push notification on buy day. To hold the coins for real, make
the same purchase in Mudrex Spot. Nothing is ever sent to the exchange.

Safe defaults: BTC + ETH, ₹500 each, every Monday 10:00 IST, at most ₹50,000 in total.
"""
from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timedelta
from typing import Any, Callable

from screener.constants import IST

from .config import USDT_INR

log = logging.getLogger("crypto")
KEY = "crypto_dca"
MAX_BUYS = 2000
FREQUENCIES = ("daily", "weekly")
DEFAULTS: dict[str, Any] = {"enabled": False, "symbols": ["BTCUSDT", "ETHUSDT"], "amount_inr": 500.0, "frequency": "weekly",
                            "weekday": 0, "hour": 10, "max_total_inr": 50_000.0}
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _price(symbol: str) -> float:
    from .manual import live_price

    return live_price(symbol)


def clean(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Defaults + the editable keys of `raw`, validated (ValueError says what is wrong)."""
    c = {**DEFAULTS, **{k: v for k, v in (raw or {}).items() if k in DEFAULTS and v is not None and v != ""}}
    syms = c["symbols"] if isinstance(c["symbols"], list) else str(c["symbols"]).split(",")
    c["symbols"] = list(dict.fromkeys(str(s).strip().upper().replace("/", "") for s in syms if str(s).strip()))
    c["enabled"] = c["enabled"] if isinstance(c["enabled"], bool) else str(c["enabled"]).lower() in ("1", "true", "yes", "on")
    c["amount_inr"], c["max_total_inr"] = float(c["amount_inr"]), float(c["max_total_inr"])
    c["weekday"], c["hour"] = int(float(c["weekday"])), int(float(c["hour"]))
    errs = []
    if not 1 <= len(c["symbols"]) <= 10 or any(not s.endswith("USDT") or not s[:-4].isalnum() for s in c["symbols"]):
        errs.append("pick 1 to 10 coins like BTCUSDT")
    if c["frequency"] not in FREQUENCIES:
        errs.append("frequency must be daily or weekly")
    if not 100 <= c["amount_inr"] <= 100_000:
        errs.append("each buy must be ₹100 to ₹1,00,000")
    if not c["amount_inr"] <= c["max_total_inr"] <= 10_000_000:
        errs.append("the total cap must be at least one buy")
    if not 0 <= c["weekday"] <= 6 or not 0 <= c["hour"] <= 23:
        errs.append("weekday 0-6 and hour 0-23")
    if errs:
        raise ValueError("; ".join(errs))
    return c


class Dca:
    def __init__(self, repos, price: Callable[[str], float] = _price, now: Callable[[], datetime] | None = None):
        self.repos, self.price = repos, price
        self.now = now or (lambda: datetime.now(IST))

    # ------------------------------------------------------------ state
    def load(self) -> dict:
        raw, _ = self.repos.kv.get(KEY)
        try:
            st = json.loads(raw) if raw else {}
        except ValueError:
            st = {}
        st["config"] = clean(st.get("config"))
        st.setdefault("buys", [])
        st.setdefault("last_run", None)
        return st

    def _save(self, st: dict) -> None:
        st["buys"] = st["buys"][-MAX_BUYS:]
        self.repos.kv.set(KEY, json.dumps(st))

    # ------------------------------------------------------------ views
    def holdings(self, st: dict, quote: bool = True) -> dict:
        rows: dict[str, dict] = {}
        for b in st["buys"]:
            r = rows.setdefault(b["symbol"], {"symbol": b["symbol"], "qty": 0.0, "invested": 0.0, "buys": 0})
            r["qty"] += b["qty"]; r["invested"] += b["inr"]; r["buys"] += 1
        fx = USDT_INR
        for r in rows.values():
            r["avg_cost"] = round(r["invested"] / fx / r["qty"], 6) if r["qty"] else None     # USDT per coin
            r["price"], r["value"], r["pnl"], r["pnl_pct"] = None, None, None, None
            if quote:
                try:
                    r["price"] = self.price(r["symbol"])
                    r["value"] = round(r["qty"] * r["price"] * fx, 2)
                    r["pnl"] = round(r["value"] - r["invested"], 2)
                    r["pnl_pct"] = round(r["pnl"] / r["invested"] * 100, 2) if r["invested"] else None
                except Exception as exc:        # a price outage never breaks the page
                    log.info("[DCA] no price for %s: %s", r["symbol"], exc)
            r["qty"], r["invested"] = round(r["qty"], 8), round(r["invested"], 2)
        total = sum(r["invested"] for r in rows.values())
        value = sum(r["value"] for r in rows.values() if r["value"] is not None)
        priced = all(r["value"] is not None for r in rows.values())
        return {"rows": list(rows.values()), "invested": round(total, 2),
                "value": round(value, 2) if rows and priced else None, "pnl": round(value - total, 2) if rows and priced else None}

    def next_due(self, st: dict) -> str | None:
        c, now = st["config"], self.now()
        if not c["enabled"]:
            return None
        day = now.date()
        for add in range(0, 8):
            d = day + timedelta(days=add)
            if c["frequency"] == "weekly" and d.weekday() != c["weekday"]:
                continue
            at = datetime(d.year, d.month, d.day, c["hour"], 0, tzinfo=IST)
            if at > now and st["last_run"] != d.isoformat():
                return at.isoformat(timespec="minutes")
        return None

    def status(self) -> dict:
        st = self.load()
        return {"config": st["config"], "weekdays": WEEKDAYS, "holdings": self.holdings(st), "buys": st["buys"][-50:][::-1],
                "next_due": self.next_due(st), "last_run": st["last_run"]}

    # ------------------------------------------------------------ changes
    def configure(self, raw: dict[str, Any]) -> dict:
        st = self.load()
        st["config"] = clean({**st["config"], **raw})
        self._save(st)
        return self.status()

    def _buy(self, st: dict, notify: Callable[[str, str], None] | None) -> list[str]:
        c, made = st["config"], []
        invested = sum(b["inr"] for b in st["buys"])
        for sym in c["symbols"]:
            if invested + c["amount_inr"] > c["max_total_inr"] + 0.01:
                made.append(f"{sym}: skipped, the ₹{c['max_total_inr']:,.0f} cap would be passed")
                continue
            try:
                px = self.price(sym)
            except Exception as exc:
                made.append(f"{sym}: skipped, no price ({exc})")
                continue
            qty = c["amount_inr"] / USDT_INR / px
            st["buys"].append({"time": self.now().isoformat(timespec="seconds"), "symbol": sym, "inr": c["amount_inr"],
                               "price": px, "qty": qty, "usdt_inr": USDT_INR})
            invested += c["amount_inr"]
            made.append(f"{sym}: ₹{c['amount_inr']:,.0f} at {px:,.4f}")
        if notify and made:
            notify("Crypto DCA buy day", "; ".join(made) + " — recorded. Buy the same in Mudrex Spot to hold them.")
        return made

    def run_now(self, notify: Callable[[str, str], None] | None = None) -> dict:
        st = self.load()
        made = self._buy(st, notify)
        self._save(st)
        return {**self.status(), "made": made}

    def tick(self, notify: Callable[[str, str], None] | None = None) -> list[str]:
        """Called every few seconds by the scheduler: buys once on each due day."""
        st = self.load()
        c, now = st["config"], self.now()
        if not c["enabled"] or st["last_run"] == now.date().isoformat() or now.hour < c["hour"]:
            return []
        if c["frequency"] == "weekly" and now.weekday() != c["weekday"]:
            return []
        made = self._buy(st, notify)
        st["last_run"] = now.date().isoformat()
        self._save(st)
        return made

    def reset(self) -> dict:
        st = self.load()
        st["buys"], st["last_run"] = [], None
        self._save(st)
        return self.status()


def backtest(symbols: list[str], days: int, amount_inr: float, frequency: str = "weekly", weekday: int = 0, hour: int = 10,
             end: int | None = None) -> dict:
    """What the plan would have done: the same ₹ each due day at that day's candle price, valued at the last close,
    next to putting the same total in on the first day (lump sum). Prices are Mudrex's public 4h candles."""
    import pandas as pd

    from .backtester import fetch_klines

    end = int(end or time.time())
    out: dict[str, dict] = {}
    for sym in symbols:
        df = fetch_klines(sym, "4h", 14400, end - days * 86400, end)
        df = df[df["ts"] + 14400 <= end].reset_index(drop=True)          # closed candles only
        t = pd.to_datetime(df["ts"], unit="s", utc=True).dt.tz_convert(IST)
        df = df.assign(day=t.dt.date, hour=t.dt.hour, wd=t.dt.weekday)
        due = df[(df["hour"] >= hour)].drop_duplicates("day")            # first candle at/after the buy hour, once a day
        if frequency == "weekly":
            due = due[due["wd"] == weekday]
        qty = (amount_inr / USDT_INR / due["close"]).sum()
        invested = amount_inr * len(due)
        last = float(df["close"].iloc[-1])
        value = float(qty * last * USDT_INR)
        cum_q = (amount_inr / USDT_INR / due["close"]).cumsum()
        marks = cum_q.to_numpy() * due["close"].to_numpy() * USDT_INR
        costs = amount_inr * (pd.Series(range(1, len(due) + 1)).to_numpy())
        worst = float(((marks / costs) - 1).min() * 100) if len(due) else 0.0
        lump = (last / float(due["close"].iloc[0]) - 1) * 100 if len(due) else 0.0
        out[sym] = {"buys": int(len(due)), "invested": round(invested, 2), "value": round(value, 2), "pnl": round(value - invested, 2),
                    "pnl_pct": round((value / invested - 1) * 100, 2) if invested else 0.0, "lump_sum_pct": round(lump, 2),
                    "worst_pct": round(worst, 2), "from": str(due["day"].iloc[0]) if len(due) else None}
    return {"days": days, "amount_inr": amount_inr, "frequency": frequency, "symbols": out}
