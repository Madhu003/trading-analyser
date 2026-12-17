"""Paper US account: USD cash + holdings + ledger in repos.kv['us_paper']. Same fee model and order rules as the real broker."""
from __future__ import annotations

import json
import math
import threading
from datetime import datetime, timezone

from .broker import MAX_ORDER, MIN_ORDER, fee_estimate

KEY = "us_paper"
START_CASH = 10_000.0
MAX_LEDGER = 2000
_lock = threading.Lock()


def _fee(value: float) -> float:
    return fee_estimate(value)["fee"]


class UsPaperAccount:
    def __init__(self, repos, cash: float = START_CASH):
        self.repos, self.default_cash = repos, float(cash)

    def _load(self) -> dict:
        raw, _ = self.repos.kv.get(KEY)
        try:
            st = json.loads(raw) if raw else None
        except ValueError:
            st = None
        if not isinstance(st, dict) or "cash" not in st:
            st = {"cash": self.default_cash, "start_cash": self.default_cash, "holdings": {}, "ledger": []}
        st.setdefault("holdings", {})
        st.setdefault("ledger", [])
        st.setdefault("start_cash", self.default_cash)
        return st

    def _save(self, st: dict) -> None:
        st["ledger"] = st["ledger"][-MAX_LEDGER:]
        self.repos.kv.set(KEY, json.dumps(st))

    def state(self) -> dict:
        return self._load()

    def reset(self, cash: float = START_CASH) -> dict:
        with _lock:
            st = {"cash": float(cash), "start_cash": float(cash), "holdings": {}, "ledger": []}
            self._save(st)
            return st

    @staticmethod
    def _px(price) -> float:
        if isinstance(price, bool) or not isinstance(price, (int, float)) or not math.isfinite(price) or price <= 0:
            raise ValueError("price must be a positive number")
        return float(price)

    @staticmethod
    def _check_value(value: float) -> None:
        if not (MIN_ORDER <= round(value, 2) <= MAX_ORDER):
            raise ValueError(f"order value ${value:.2f} outside ${MIN_ORDER:.0f}..${MAX_ORDER:,.0f}")

    def _log(self, st, side, sym, qty, price, value, fee, pnl=None) -> dict:
        e = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "side": side, "symbol": sym, "qty": qty,
             "price": price, "value": round(value, 2), "fee": fee, "cash_after": round(st["cash"], 2), "pnl": pnl}
        st["ledger"].append(e)
        return e

    def buy(self, symbol: str, usd: float | None = None, qty: float | None = None, *, price: float) -> dict:
        sym, px = str(symbol).strip().upper(), self._px(price)
        if (usd is None) == (qty is None):
            raise ValueError("give exactly one of usd or qty")
        if usd is not None:
            if not isinstance(usd, (int, float)) or not math.isfinite(usd) or usd <= 0:
                raise ValueError("usd must be positive")
            qty = math.floor(usd / px * 1e9) / 1e9
        if not isinstance(qty, (int, float)) or not math.isfinite(qty) or qty <= 0:
            raise ValueError("qty must be positive")
        qty = round(float(qty), 9)
        value = qty * px
        self._check_value(value)
        fee = _fee(value)
        with _lock:
            st = self._load()
            if value + fee > st["cash"] + 1e-9:
                raise ValueError(f"not enough cash: need ${value + fee:.2f}, have ${st['cash']:.2f}")
            h = st["holdings"].get(sym, {"qty": 0.0, "avg": 0.0})
            total = h["qty"] + qty
            h = {"qty": round(total, 9), "avg": (h["qty"] * h["avg"] + qty * px) / total}
            st["holdings"][sym] = h
            st["cash"] -= value + fee
            e = self._log(st, "BUY", sym, qty, px, value, fee)
            self._save(st)
            return e

    def sell(self, symbol: str, qty: float | None = None, *, price: float) -> dict:
        sym, px = str(symbol).strip().upper(), self._px(price)
        with _lock:
            st = self._load()
            h = st["holdings"].get(sym)
            if not h or h["qty"] <= 0:
                raise ValueError(f"no {sym} held (no shorting)")
            q = h["qty"] if qty is None else round(float(qty), 9)
            if not math.isfinite(q) or q <= 0:
                raise ValueError("qty must be positive")
            if q > h["qty"] + 1e-9:
                raise ValueError(f"cannot sell {q:g} {sym}: only {h['qty']:g} held (no shorting)")
            q = min(q, h["qty"])
            value = q * px
            self._check_value(value)
            fee = _fee(value)
            pnl = round((px - h["avg"]) * q - fee, 2)
            st["cash"] += value - fee
            left = round(h["qty"] - q, 9)
            if left <= 1e-9:
                del st["holdings"][sym]
            else:
                h["qty"] = left
            e = self._log(st, "SELL", sym, q, px, value, fee, pnl)
            self._save(st)
            return e

    def equity(self, prices: dict[str, float]) -> float:
        """Cash + holdings at the given prices (a symbol with no price is valued at its average cost)."""
        st = self._load()
        tot = st["cash"]
        for sym, h in st["holdings"].items():
            tot += h["qty"] * float(prices.get(sym) or h["avg"])
        return round(tot, 2)
