"""
US prices from Yahoo's public chart endpoint (Upstox US has no market data). Prices ONLY: orders go through Upstox.
Strict on purpose: bad bars are dropped, stale or empty data raises DataError (callers must not trade on it).
"""
from __future__ import annotations

import logging
import re
import threading
import time
from datetime import datetime
from urllib.parse import quote as _urlquote

import pandas as pd

log = logging.getLogger("us.data")

BASE = "https://query1.finance.yahoo.com/v8/finance/chart/"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
TZ = "US/Eastern"
TTL_DAILY, TTL_INTRADAY, TTL_QUOTE = 30 * 60, 20, 15
MAX_DAILY_AGE_DAYS = 6
RETRIES, BACKOFF = 2, 0.8
INTERVALS = {"1m", "2m", "5m", "15m", "30m", "60m", "90m"}
_SYM = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}$")


class DataError(Exception):
    """No usable price data (empty, HTTP error, stale, malformed). Never trade on it."""


class _Retry(DataError):
    """Transient failure (network, 429, 5xx): worth another attempt."""


# --------------------------------------------------------------------------- injectable edges (tests patch these)
def _get(url: str, params: dict) -> dict:
    """Yahoo chart JSON for `url` (.../chart/<SYMBOL>). Plain HTTP calls to Yahoo are answered with 429 almost everywhere, so the
    data comes through the yfinance library (it does Yahoo's cookie handshake) and is rebuilt into the same chart JSON shape."""
    sym = url.rsplit("/", 1)[-1]
    try:
        import yfinance as yf
    except ImportError:
        return _get_http(url, params)
    try:
        h = yf.Ticker(sym).history(period=params.get("range", "1mo"), interval=params.get("interval", "1d"),
                                   auto_adjust=False, actions=False, prepost=False, raise_errors=False)
    except Exception as exc:
        msg = str(exc)
        raise (_Retry if ("429" in msg or "Too Many" in msg or "timed out" in msg or "Connection" in msg) else DataError)(
            f"yfinance: {type(exc).__name__}") from None
    if h is None or h.empty:
        raise DataError("no data returned")
    h = h.dropna(subset=["Close"])
    ts = [int(t.timestamp()) for t in h.index]
    quote = {k.lower(): [None if v != v else float(v) for v in h[k]] for k in ("Open", "High", "Low", "Close", "Volume")}
    return {"chart": {"result": [{"meta": {"regularMarketPrice": float(h["Close"].iloc[-1])}, "timestamp": ts,
                                  "indicators": {"quote": [quote]}}], "error": None}}


def _get_http(url: str, params: dict) -> dict:
    import requests

    try:
        r = requests.get(url, params=params, headers={"User-Agent": UA, "Accept": "application/json"}, timeout=10)
    except requests.RequestException as exc:
        raise _Retry(f"network error: {type(exc).__name__}") from None
    if r.status_code == 429 or r.status_code >= 500:
        raise _Retry(f"HTTP {r.status_code}")
    if r.status_code >= 400:
        raise DataError(f"HTTP {r.status_code}")
    try:
        return r.json()
    except ValueError:
        raise DataError("response is not JSON") from None


def _sleep(s: float) -> None:
    time.sleep(s)


def _mono() -> float:
    return time.monotonic()


def _now() -> datetime:
    """Now as US/Eastern wall clock, tz-naive (same convention as the bar times)."""
    return pd.Timestamp.now(tz=TZ).tz_localize(None).to_pydatetime()


# --------------------------------------------------------------------------- health + cache
_lock = threading.Lock()
_cache: dict[tuple, tuple[float, object]] = {}
_health = {"ok": None, "last_error": None, "last_ok": None}


def _note(ok: bool, err: str | None = None) -> None:
    with _lock:
        _health["ok"] = ok
        if ok:
            _health["last_ok"] = _now().isoformat(timespec="seconds")
        else:
            _health["last_error"] = err


def data_health() -> dict:
    with _lock:
        return dict(_health)


def clear_cache() -> None:
    with _lock:
        _cache.clear()


def _cached(key: tuple, ttl: float, load):
    with _lock:
        hit = _cache.get(key)
        if hit and hit[0] > _mono():
            return hit[1]
    val = load()
    with _lock:
        _cache[key] = (_mono() + ttl, val)
    return val


def _symbol(symbol: str) -> str:
    s = str(symbol or "").strip().upper().replace(".", "-")
    if not _SYM.match(s):
        raise DataError(f"bad symbol {symbol!r}")
    return s


def _chart(symbol: str, rng: str, interval: str) -> dict:
    url = BASE + _urlquote(symbol)
    params = {"range": rng, "interval": interval, "includePrePost": "false", "events": "div,split"}
    last: Exception | None = None
    for attempt in range(RETRIES + 1):
        try:
            data = _get(url, params)
            _note(True)
            return data
        except _Retry as exc:
            last = exc
            if attempt < RETRIES:
                _sleep(BACKOFF * (2 ** attempt))
        except DataError as exc:
            last = exc
            break
    _note(False, f"{symbol}: {last}")
    raise DataError(f"{symbol}: {last}")


# --------------------------------------------------------------------------- parsing
def _result(js: dict) -> dict:
    chart = (js or {}).get("chart") or {}
    if chart.get("error"):
        raise DataError(f"Yahoo error: {chart['error'].get('description') or chart['error']}")
    res = chart.get("result")
    if not res or not isinstance(res, list) or not res[0]:
        raise DataError("empty chart result")
    return res[0]


def parse_chart(js: dict, daily: bool = True) -> pd.DataFrame:
    """Yahoo chart JSON -> Time,Open,High,Low,Close,Volume. Daily Time = date (midnight); intraday = US/Eastern wall clock, tz-naive.
    Drops null / non-positive / inconsistent bars; sorted, unique. Raises DataError when nothing valid remains."""
    res = _result(js)
    ts = res.get("timestamp") or []
    try:
        q = res["indicators"]["quote"][0]
        cols = {k: q[k.lower()] for k in ("Open", "High", "Low", "Close", "Volume")}
    except (KeyError, IndexError, TypeError):
        raise DataError("chart has no quote data") from None
    if not ts or any(len(v) != len(ts) for v in cols.values()):
        raise DataError("chart has no bars or ragged columns")
    df = pd.DataFrame({"ts": ts, **cols})
    for c in ("ts", "Open", "High", "Low", "Close", "Volume"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["Volume"] = df["Volume"].fillna(0)
    df = df.dropna(subset=["ts", "Open", "High", "Low", "Close"])
    ohlc = ["Open", "High", "Low", "Close"]
    df = df[(df[ohlc] > 0).all(axis=1) & (df["Volume"] >= 0) & (df["High"] >= df["Low"])
            & (df["High"] >= df[["Open", "Close"]].max(axis=1) - 1e-9) & (df["Low"] <= df[["Open", "Close"]].min(axis=1) + 1e-9)]
    if df.empty:
        raise DataError("no valid bars")
    t = pd.to_datetime(df["ts"].astype("int64"), unit="s", utc=True).dt.tz_convert(TZ).dt.tz_localize(None)
    df.insert(0, "Time", t.dt.normalize() if daily else t)
    df = df.drop(columns="ts").sort_values("Time").drop_duplicates("Time", keep="last").reset_index(drop=True)
    return df[["Time", "Open", "High", "Low", "Close", "Volume"]]


def parse_quote(js: dict) -> float:
    meta = _result(js).get("meta") or {}
    try:
        p = float(meta.get("regularMarketPrice"))
    except (TypeError, ValueError):
        raise DataError("no regularMarketPrice") from None
    if not p > 0 or p != p or p == float("inf"):
        raise DataError(f"bad price {p}")
    return p


# --------------------------------------------------------------------------- public API
def fetch_daily(symbol: str, years: int = 2) -> pd.DataFrame:
    sym, years = _symbol(symbol), max(1, min(int(years), 10))

    def load() -> pd.DataFrame:
        df = parse_chart(_chart(sym, f"{years}y", "1d"), daily=True)
        age = (_now().date() - df["Time"].iloc[-1].date()).days
        if age > MAX_DAILY_AGE_DAYS:
            raise DataError(f"{sym}: stale daily data (last bar {df['Time'].iloc[-1].date()}, {age} days old)")
        return df

    return _cached(("d", sym, years), TTL_DAILY, load).copy()


def fetch_intraday(symbol: str, interval: str = "5m", days: int = 5, max_age: float | None = None) -> pd.DataFrame:
    """Intraday bars (last bar may still be forming). max_age = minutes; the last bar older than that raises DataError."""
    sym = _symbol(symbol)
    if interval not in INTERVALS:
        raise DataError(f"bad interval {interval!r}")
    days = max(1, min(int(days), 60))
    df = _cached(("i", sym, interval, days), TTL_INTRADAY,
                 lambda: parse_chart(_chart(sym, f"{days}d", interval), daily=False))
    if max_age is not None:
        age = (_now() - df["Time"].iloc[-1].to_pydatetime()).total_seconds() / 60
        if age > max_age:
            raise DataError(f"{sym}: stale intraday data (last bar {age:.0f} min old, max {max_age:g})")
    return df.copy()


def quote(symbol: str) -> float:
    sym = _symbol(symbol)
    return _cached(("q", sym), TTL_QUOTE, lambda: parse_quote(_chart(sym, "1d", "1m")))
