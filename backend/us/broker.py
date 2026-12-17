"""
Upstox US-stocks broker (orders only; Upstox has no US prices). Strict client-side validation BEFORE any HTTP, one place()
attempt only (never retried: UDAPI1319 / a timeout means the order MAY exist, check order_book(tag=...)).
Endpoints verified against upstox.com/developer/api-documentation/us-stocks/* (2026-12). Every path is a constant.
"""
from __future__ import annotations

import gzip
import json
import logging
import math
import re
import threading
import time
from decimal import Decimal
from pathlib import Path

log = logging.getLogger("us.broker")

BASE = "https://api.upstox.com/v2/us"
P_PLACE, P_CANCEL = "/order/place", "/order/cancel"                 # POST / DELETE ?order_id=
P_BOOK, P_ORDER = "/order/retrieve-all", "/order/details"            # GET [?tag=] / GET ?order_id=
P_HOLDINGS, P_FUNDS = "/portfolio/holdings", "/funds"
P_ESTIMATE, P_STATUS, P_HOLIDAYS = "/order/estimate", "/market/status", "/market/holidays"   # POST / GET / GET[/YYYY-MM-DD]
INSTRUMENTS_URL = "https://assets.upstox.com/market-quote/instruments/exchange/US.json.gz"
CACHE_FILE = Path(__file__).resolve().parent.parent / "cache" / "us_instruments.json"
MIN_ORDER, MAX_ORDER = 1.0, 40_000.0
FEE_MIN, FEE_RATE = 1.0, 0.001
_SYM = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}$")
_ID = re.compile(r"^[A-Za-z0-9\-]+$")


class UsApiError(Exception):
    def __init__(self, code: str, message: str, http: int | None = None, maybe_placed: bool = False):
        super().__init__(f"{code}: {message}" + (f" (HTTP {http})" if http else ""))
        self.code, self.message, self.http, self.maybe_placed = code, message, http, maybe_placed


def fee_estimate(value_usd: float) -> dict:
    """Upstox US brokerage ~ max($1, 0.1% of value). Estimate only: estimate() asks Upstox for the real charges."""
    v = float(value_usd)
    return {"fee": round(max(FEE_MIN, v * FEE_RATE), 2),
            "note": "estimate: max($1, 0.1% of value); statutory fees extra. A fee this size makes tiny orders poor value."}


def min_sensible_order() -> float:
    """Below ~$1000 the $1 minimum fee exceeds 0.1%: not worth trading."""
    return 1000.0


class RateLimiter:
    """Thread-safe token bucket: `rate` tokens/s, burst = rate. clock/sleep injectable for tests."""

    def __init__(self, rate: float, clock=time.monotonic, sleep=time.sleep):
        self.rate, self.cap, self.clock, self.sleep = float(rate), float(rate), clock, sleep
        self.tokens, self.last, self.lock = float(rate), clock(), threading.Lock()

    def acquire(self) -> None:
        while True:
            with self.lock:
                now = self.clock()
                self.tokens = min(self.cap, self.tokens + (now - self.last) * self.rate)
                self.last = now
                if self.tokens >= 1 - 1e-9:
                    self.tokens -= 1
                    return
                wait = (1 - self.tokens) / self.rate
            self.sleep(wait)


def _fetch_instruments() -> bytes:
    import requests

    r = requests.get(INSTRUMENTS_URL, timeout=30)
    r.raise_for_status()
    return r.content


def _truthy(v) -> bool:
    return v is True or (isinstance(v, str) and v.strip().lower() in ("true", "1", "yes"))


class Instruments:
    """US instrument master (gzip JSON), cached on disk and refreshed daily; a stale cache is used if the download fails."""

    def __init__(self, fetcher=_fetch_instruments, path: Path = CACHE_FILE, clock=time.time, max_age: float = 86400):
        self.fetcher, self.path, self.clock, self.max_age = fetcher, Path(path), clock, max_age
        self._by: dict[str, dict] | None = None
        self._loaded = 0.0
        self._lock = threading.Lock()

    def _index(self, rows: list) -> dict[str, dict]:
        out = {}
        for r in rows:
            sym = str(r.get("trading_symbol") or "").upper()
            if sym:
                out[sym] = r
        if not out:
            raise ValueError("empty instrument list")
        return out

    def _load(self) -> dict[str, dict]:
        now = self.clock()
        fresh = self.path.exists() and now - self.path.stat().st_mtime < self.max_age
        if not fresh:
            try:
                rows = json.loads(gzip.decompress(self.fetcher()))
                by = self._index(rows)
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.path.with_suffix(".tmp")
                tmp.write_text(json.dumps(rows))
                tmp.replace(self.path)
                return by
            except Exception as exc:
                log.warning("US instruments download failed (%s: %s); using cached copy if any", type(exc).__name__, exc)
                if not self.path.exists():
                    raise UsApiError("INSTRUMENTS", "instrument list unavailable and no cache") from None
        return self._index(json.loads(self.path.read_text()))

    def _all(self) -> dict[str, dict]:
        with self._lock:
            if self._by is None or self.clock() - self._loaded > self.max_age:
                self._by, self._loaded = self._load(), self.clock()
            return self._by

    def get(self, sym: str) -> dict | None:
        return self._all().get(str(sym).strip().upper())

    def fractionable(self, sym: str) -> bool:
        i = self.get(sym)
        return bool(i) and _truthy(i.get("fractionable"))

    def tradable(self, sym: str) -> bool:
        i = self.get(sym)
        return bool(i) and _truthy(i.get("tradable"))


def _dec(x, name: str) -> Decimal:
    if isinstance(x, bool) or not isinstance(x, (int, float, str, Decimal)):
        raise ValueError(f"{name} must be a number")
    try:
        d = Decimal(str(x))
    except Exception:
        raise ValueError(f"{name} is not a number") from None
    if not d.is_finite() or d <= 0:
        raise ValueError(f"{name} must be a positive number")
    return d


def _places(d: Decimal) -> int:
    return max(0, -d.normalize().as_tuple().exponent)


def _mutating(method: str) -> bool:
    return method in ("POST", "DELETE")


def _send(method, url, headers, params, body, timeout):
    import requests

    r = requests.request(method, url, headers=headers, params=params, json=body, timeout=timeout)
    try:
        js = r.json()
    except ValueError:
        js = None
    return r.status_code, js


class UsBroker:
    def __init__(self, token: str, instruments: Instruments | None = None, transport=_send, clock=time.monotonic,
                 sleep=time.sleep, timeout: float = 15):
        if not token:
            raise ValueError("Upstox access token required")
        self._token, self.transport, self.timeout = token, transport, timeout
        self.instruments = instruments or Instruments()
        self.order_limit = RateLimiter(3, clock, sleep)     # place + cancel
        self.read_limit = RateLimiter(10, clock, sleep)

    # ------------------------------------------------------------------ transport
    def _request(self, method: str, path: str, params: dict | None = None, body: dict | None = None, orders: bool = False):
        (self.order_limit if orders else self.read_limit).acquire()
        headers = {"Authorization": f"Bearer {self._token}", "Accept": "application/json", "Content-Type": "application/json"}
        mut = _mutating(method)
        try:
            http, js = self.transport(method, BASE + path, headers, params, body, self.timeout)
        except Exception as exc:                          # network failure: for a write the order may have been sent
            kind = type(exc).__name__
            definitely_unsent = kind == "ConnectTimeout"
            log.warning("US %s %s failed: %s", method, path, kind)
            raise UsApiError("NETWORK", f"{kind} talking to Upstox", maybe_placed=mut and not definitely_unsent) from None
        ok = isinstance(js, dict) and js.get("status") == "success" and 200 <= http < 300
        if ok:
            return js.get("data")
        err = {}
        if isinstance(js, dict):
            errs = js.get("errors")
            err = errs[0] if isinstance(errs, list) and errs and isinstance(errs[0], dict) else js
        code = str(err.get("errorCode") or err.get("error_code") or err.get("code") or f"HTTP{http}")
        msg = str(err.get("message") or err.get("msg") or "request failed")
        maybe = code == "UDAPI1319" or (mut and http >= 500 and code != "UDAPI1317" and code != "UDAPI1318")
        log.warning("US %s %s -> %s %s", method, path, code, msg)
        raise UsApiError(code, msg, http, maybe_placed=maybe)

    # ------------------------------------------------------------------ validation
    def _validate(self, symbol, side, order_type, quantity, amount, price, tag, ref_price, holdings) -> dict:
        sym = str(symbol or "").strip().upper()
        if not _SYM.match(sym):
            raise ValueError(f"bad symbol {symbol!r}")
        if side not in ("BUY", "SELL"):
            raise ValueError("side must be BUY or SELL")
        if order_type not in ("MARKET", "LIMIT"):
            raise ValueError("order_type must be MARKET or LIMIT")
        if (quantity is None) == (amount is None):
            raise ValueError("give exactly one of quantity or amount")
        if tag is not None and (not isinstance(tag, str) or not tag or len(tag) > 40):
            raise ValueError("tag must be 1-40 characters")
        inst = self.instruments.get(sym)
        if not inst:
            raise ValueError(f"{sym} is not a US instrument")
        if not self.instruments.tradable(sym):
            raise ValueError(f"{sym} is not tradable")
        frac = self.instruments.fractionable(sym)
        px = None
        if order_type == "MARKET":
            if price is not None:
                raise ValueError("price must be omitted for MARKET orders")
        else:
            px = _dec(price, "price") if price is not None else None
            if px is None:
                raise ValueError("price is required for LIMIT orders")
            if _places(px) > (2 if px >= 1 else 4):
                raise ValueError("price allows 2 decimals (>= $1) or 4 decimals (< $1)")
        ref = _dec(ref_price, "ref_price") if ref_price is not None else None
        qty = amt = None
        if quantity is not None:
            qty = _dec(quantity, "quantity")
            if _places(qty) > 9:
                raise ValueError("quantity allows at most 9 decimals")
            if qty != qty.to_integral_value() and not frac:
                raise ValueError(f"{sym} is not fractionable: whole shares only")
            unit = px if px is not None else ref
            if unit is None:
                raise ValueError("ref_price (current quote) required to check the value of a MARKET quantity order")
            value = qty * unit
        else:
            amt = _dec(amount, "amount")
            if _places(amt) > 2:
                raise ValueError("amount allows at most 2 decimals")
            if not frac:
                raise ValueError(f"{sym} is not fractionable: amount orders not allowed")
            value = amt
        if not (Decimal(str(MIN_ORDER)) <= value <= Decimal(str(MAX_ORDER))):
            raise ValueError(f"order value ${float(value):.2f} outside ${MIN_ORDER:.0f}..${MAX_ORDER:,.0f}")
        if side == "SELL" and holdings is not None:
            held = self._held(holdings, sym)
            want = qty if qty is not None else (amt / (px or ref) if (px or ref) else None)
            if want is None:
                raise ValueError("ref_price required to check an amount SELL against holdings")
            if held <= 0 or want > Decimal(str(held)) + Decimal("1e-9"):
                raise ValueError(f"cannot sell {float(want):g} {sym}: only {held:g} held (no shorting)")
        body = {"instrument_key": inst.get("instrument_key") or f"US_EQ|{sym}", "transaction_type": side,
                "order_type": order_type, "validity": "DAY"}
        if qty is not None:
            body["quantity"] = float(qty) if qty != qty.to_integral_value() else int(qty)
        else:
            body["amount"] = float(amt)
        if px is not None:
            body["price"] = float(px)
        if tag:
            body["tag"] = tag
        return body

    @staticmethod
    def _held(holdings, sym: str) -> float:
        if isinstance(holdings, dict):
            v = holdings.get(sym, 0)
            return float(v.get("qty", 0) if isinstance(v, dict) else v or 0)
        for h in holdings:                                      # the list returned by holdings()
            if str(h.get("trading_symbol", "")).upper() == sym:
                return float(h.get("available_quantity", h.get("quantity", 0)) or 0)
        return 0.0

    # ------------------------------------------------------------------ orders
    def place(self, symbol, side, order_type, quantity=None, amount=None, price=None, tag=None, *,
              ref_price=None, holdings=None) -> str:
        """Returns the order id. ref_price = current quote, REQUIRED for MARKET quantity orders (value check) and amount SELLs.
        holdings = {symbol: qty} or the holdings() list: when given a SELL may not exceed it. One attempt only."""
        side, order_type = str(side).upper(), str(order_type).upper()
        body = self._validate(symbol, side, order_type, quantity, amount, price, tag, ref_price, holdings)
        data = self._request("POST", P_PLACE, body=body, orders=True)
        oid = (data or {}).get("order_id") if isinstance(data, dict) else None
        if not oid:
            raise UsApiError("NO_ORDER_ID", "success without an order_id; check the order book", maybe_placed=True)
        log.info("US order placed %s %s %s %s", side, body["instrument_key"], order_type, oid)
        return str(oid)

    @staticmethod
    def _oid(order_id) -> str:
        if not isinstance(order_id, str) or not _ID.match(order_id):
            raise ValueError("bad order_id")
        return order_id

    def cancel(self, order_id: str) -> str:
        data = self._request("DELETE", P_CANCEL, params={"order_id": self._oid(order_id)}, orders=True)
        return str((data or {}).get("order_id", order_id))

    def order_book(self, tag: str | None = None) -> list[dict]:
        if tag is not None and not (0 < len(tag) <= 40):
            raise ValueError("tag must be 1-40 characters")
        return list(self._request("GET", P_BOOK, params={"tag": tag} if tag else None) or [])

    def order(self, order_id: str) -> dict:
        return self._request("GET", P_ORDER, params={"order_id": self._oid(order_id)}) or {}

    # ------------------------------------------------------------------ account / market
    def holdings(self) -> list[dict]:
        return list(self._request("GET", P_HOLDINGS) or [])

    def funds(self) -> dict:
        return self._request("GET", P_FUNDS) or {}

    def estimate(self, symbol, side, order_type, quantity, price=None) -> dict:
        """Upstox's own charge estimate. price = limit price, or for MARKET the reference quote."""
        ot = str(order_type).upper()
        body = self._validate(symbol, str(side).upper(), ot, quantity, None, price if ot == "LIMIT" else None, None, price, None)
        body.pop("validity", None)
        if ot == "MARKET" and price is not None:
            body["price"] = float(price)
        return self._request("POST", P_ESTIMATE, body=body) or {}

    def market_status(self) -> dict:
        return self._request("GET", P_STATUS) or {}

    def holidays(self, date: str | None = None) -> list[dict]:
        if date is not None and not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
            raise ValueError("date must be YYYY-MM-DD")
        return list(self._request("GET", P_HOLIDAYS + (f"/{date}" if date else "")) or [])

    def is_open(self) -> bool:
        """True only when Upstox says NORMAL_OPEN; any error counts as closed (fail safe)."""
        try:
            return str(self.market_status().get("status")) == "NORMAL_OPEN"
        except UsApiError:
            return False
