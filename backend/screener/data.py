"""
Price history loader: Upstox -> yfinance -> (optional) dummy.

Returns one long DataFrame: Date, Open, High, Low, Close, Volume, Symbol.
Each symbol is cached as parquet under cache/prices/<source>/ and refreshed
once per day.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta

import numpy as np
import pandas as pd

from .settings import Settings
from .universe import Stock
from .upstox import UpstoxClient

log = logging.getLogger("screener")

COLS = ["Date", "Open", "High", "Low", "Close", "Volume"]
# Common split / bonus ratios on NSE (new shares per old share).
SPLIT_RATIOS = (1.5, 2, 2.5, 3, 4, 5, 10)


def history_start(settings: Settings) -> str:
    """Backtest start minus the lookback warm-up (52W high needs a year first)."""
    bars = max(settings.lookback_bars, settings.trail_bars) + 2
    warmup = bars * 7 + 14 if settings.timeframe == "weekly" else int(bars * 1.5) + 10  # -> calendar days
    return (date.fromisoformat(settings.backtest_start) - timedelta(days=warmup)).isoformat()


def adjust_splits(df: pd.DataFrame) -> pd.DataFrame:
    """
    Upstox candles are not adjusted for splits/bonuses. A 1:2 split looks like a
    50% crash and would fire a 30% stop-loss that never happened. Detect
    overnight drops that match a standard split ratio and scale earlier bars.
    """
    if len(df) < 2:
        return df
    df = df.copy()
    ratio = df["Close"].shift(1) / df["Open"]
    for i in np.where(ratio > 1.4)[0]:
        r = ratio.iloc[i]
        match = next((k for k in SPLIT_RATIOS if abs(r / k - 1) < 0.04), None)
        if match:
            df.loc[: i - 1, ["Open", "High", "Low", "Close"]] /= match
            df.loc[: i - 1, "Volume"] *= match
            log.info("[DATA] split/bonus x%s adjusted on %s", match, df.loc[i, "Date"].date())
    return df


def _cache_file(settings: Settings, source: str, symbol: str):
    d = settings.cache_path / "prices" / source
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{symbol}.parquet"


def _read_cache(settings, source, symbol, start) -> pd.DataFrame | None:
    f = _cache_file(settings, source, symbol)
    if not f.exists():
        return None
    if date.fromtimestamp(f.stat().st_mtime) != date.today():
        return None  # refresh daily so today's screen uses fresh closes
    df = pd.read_parquet(f)
    if df.empty or df["Date"].min() > pd.Timestamp(start) + pd.Timedelta(days=10):
        return None
    return df


def _fetch_upstox(settings, stocks, start, end) -> dict[str, pd.DataFrame]:
    client = UpstoxClient(settings)
    out = {}
    for s in stocks:
        try:
            df = client.daily_candles(s.upstox_key, start, end)
            if not df.empty:
                out[s.symbol] = adjust_splits(df)
        except Exception as exc:
            log.warning("[UPSTOX] %s failed: %s", s.symbol, exc)
    return out


def _fetch_yfinance(settings, stocks, start, end) -> dict[str, pd.DataFrame]:
    try:
        import yfinance as yf
    except ImportError:
        log.warning("[YFINANCE] not installed: pip install yfinance")
        return {}
    tickers = [s.yf_ticker for s in stocks]
    end_excl = (date.fromisoformat(end) + timedelta(days=1)).isoformat()
    raw = yf.download(tickers, start=start, end=end_excl, auto_adjust=True,
                      progress=False, group_by="ticker", threads=True)
    out = {}
    for s in stocks:
        try:
            df = raw[s.yf_ticker] if isinstance(raw.columns, pd.MultiIndex) else raw
            df = df.dropna(subset=["Close"]).reset_index()
            if df.empty:
                continue
            df["Date"] = pd.to_datetime(df["Date"]).dt.tz_localize(None).dt.normalize()
            out[s.symbol] = df[COLS].reset_index(drop=True)
        except Exception as exc:
            log.warning("[YFINANCE] %s failed: %s", s.symbol, exc)
    return out


def _fake(stocks, start, end) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(42)
    dates = pd.bdate_range(start, end)
    out = {}
    for i, s in enumerate(stocks):
        close = (300 + 37 * i) * np.cumprod(1 + rng.normal(0.0004, 0.018, len(dates)))
        out[s.symbol] = pd.DataFrame({
            "Date": dates,
            "Open": close * rng.uniform(0.995, 1.005, len(dates)),
            "High": close * rng.uniform(1.002, 1.02, len(dates)),
            "Low": close * rng.uniform(0.98, 0.998, len(dates)),
            "Close": close,
            "Volume": rng.integers(100_000, 5_000_000, len(dates)),
        })
    return out


def _load_from(source, settings, stocks, start, end) -> dict[str, pd.DataFrame]:
    if source == "dummy":
        return _fake(stocks, start, end)
    frames, todo = {}, []
    for s in stocks:
        cached = _read_cache(settings, source, s.symbol, start)
        if cached is not None:
            frames[s.symbol] = cached
        else:
            todo.append(s)
    if todo:
        log.info("[%s] downloading %d symbols (%d cached)", source.upper(), len(todo), len(frames))
        fetched = (_fetch_upstox if source == "upstox" else _fetch_yfinance)(settings, todo, start, end)
        for sym, df in fetched.items():
            df.to_parquet(_cache_file(settings, source, sym), index=False)
            frames[sym] = df
    return frames


def load_prices(settings: Settings, stocks: list[Stock]) -> tuple[pd.DataFrame, str]:
    """Returns (prices, source_actually_used)."""
    start, end = history_start(settings), settings.end_date

    if settings.data_source == "auto":
        order = (["upstox"] if settings.has_upstox_token else []) + ["yfinance"]
    elif settings.data_source == "upstox":
        order = ["upstox", "yfinance"]
    else:
        order = [settings.data_source]
    if settings.allow_dummy_fallback and "dummy" not in order:
        order.append("dummy")

    for source in order:
        if source == "upstox" and not settings.has_upstox_token:
            log.warning("[UPSTOX] no access token — skipping")
            continue
        frames = _load_from(source, settings, stocks, start, end)
        # accept a source only if it covered most of the universe
        if frames and len(frames) >= max(1, int(0.8 * len(stocks))):
            missing = sorted({s.symbol for s in stocks} - set(frames))
            if missing:
                log.warning("[%s] no data for: %s", source.upper(), ", ".join(missing))
            df = pd.concat([f.assign(Symbol=sym) for sym, f in frames.items()], ignore_index=True)
            df = df[(df["Date"] >= start) & (df["Date"] <= end)]
            df[COLS[1:]] = df[COLS[1:]].apply(pd.to_numeric, errors="coerce")
            df = df.dropna(subset=["Open", "High", "Low", "Close"])
            # Upstox returns 0-price candles for days before a stock listed (e.g. MAZDOCK pre-2020)
            df = df[(df[["Open", "High", "Low", "Close"]] > 0).all(axis=1)]
            return df.sort_values(["Symbol", "Date"]).reset_index(drop=True), source
        log.warning("[%s] returned data for only %d/%d symbols", source.upper(), len(frames), len(stocks))

    raise RuntimeError(
        "No price data from any source. Check your internet / Upstox token, "
        "or set ALLOW_DUMMY_FALLBACK=true to try the pipeline on fake data."
    )
