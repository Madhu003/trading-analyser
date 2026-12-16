"""
Crypto entry / exit rules. Every strategy turns closed candles into the same four flags the bot and the backtester use:

    long_entry / short_entry   open a position at the next open
    cross_up / cross_down      "the signal turned bullish / bearish": closes an opposite position at the next open

    ema         9/21 EMA crossover, with the 200 EMA as the trend filter (the original rule)
    donchian    Turtle breakout: close above the previous N-candle high (short: below the low), only when the 200 EMA agrees
                and ADX says the market is trending. Leaves on a close beyond the previous M-candle opposite extreme.
    supertrend  ATR band that flips long / short; trade the flip in the 200 EMA's direction, leave on the opposite flip
    momentum    time-series momentum: long while the return over the last N candles is clearly positive (and price is
                above the 200 EMA), short while clearly negative; leave when the return fades back through zero

Each row uses only itself and earlier candles. All of them also have the exchange-side ATR stop (see config).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

STRATEGIES: dict[str, dict[str, str]] = {
    "donchian": {"label": "Donchian breakout (Turtle)", "short": "breakout",
                 "about": "Buys a new 20-candle high, sells a new 20-candle low, only in a trend. Few trades; the winners are large."},
    "supertrend": {"label": "Supertrend", "short": "supertrend flip",
                   "about": "Follows an ATR line that flips between long and short. Stays in a trend until the line flips back."},
    "momentum": {"label": "Time-series momentum", "short": "momentum turn",
                 "about": "Long while the last ~3 weeks are clearly up, short while clearly down. Simple and slow."},
    "ema": {"label": "9/21 EMA crossover", "short": "9/21 crossover",
            "about": "Trades the 9 EMA crossing the 21 EMA in the 200 EMA's direction. Many trades, small moves."},
}
DEFAULT_STRATEGY = "donchian"


def label(strategy: str) -> str:
    return STRATEGIES.get(strategy, STRATEGIES["ema"])["label"]


def flip_name(strategy: str) -> str:
    return STRATEGIES.get(strategy, STRATEGIES["ema"])["short"]


def adx(d: pd.DataFrame, period: int = 14) -> pd.Series:
    """Wilder's ADX: how strongly the market trends (not which way). Below ~20 it is chop."""
    up, down = d["high"].diff(), -d["low"].diff()
    plus = pd.Series(np.where((up > down) & (up > 0), up, 0.0), index=d.index)
    minus = pd.Series(np.where((down > up) & (down > 0), down, 0.0), index=d.index)
    prev = d["close"].shift(1)
    tr = pd.concat([d["high"] - d["low"], (d["high"] - prev).abs(), (d["low"] - prev).abs()], axis=1).max(axis=1)
    a = 1 / period
    atr = tr.ewm(alpha=a, adjust=False, min_periods=period).mean()
    pdi = 100 * plus.ewm(alpha=a, adjust=False, min_periods=period).mean() / atr
    mdi = 100 * minus.ewm(alpha=a, adjust=False, min_periods=period).mean() / atr
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    return dx.ewm(alpha=a, adjust=False, min_periods=period).mean()


def supertrend(d: pd.DataFrame, period: int, mult: float) -> pd.Series:
    """+1 while price is above the Supertrend line, -1 while below (NaN until enough candles)."""
    h, lo, c = d["high"].to_numpy(), d["low"].to_numpy(), d["close"].to_numpy()
    prev = np.concatenate([[np.nan], c[:-1]])
    tr = np.nanmax(np.vstack([h - lo, np.abs(h - prev), np.abs(lo - prev)]), axis=0)
    atr = pd.Series(tr).ewm(alpha=1 / period, adjust=False, min_periods=period).mean().to_numpy()
    mid = (h + lo) / 2
    upper, lower = mid + mult * atr, mid - mult * atr
    fu, fl = upper.copy(), lower.copy()
    direction = np.full(len(c), np.nan)
    for i in range(1, len(c)):
        if np.isnan(atr[i]):
            continue
        fu[i] = upper[i] if (upper[i] < fu[i - 1] or c[i - 1] > fu[i - 1] or np.isnan(fu[i - 1])) else fu[i - 1]
        fl[i] = lower[i] if (lower[i] > fl[i - 1] or c[i - 1] < fl[i - 1] or np.isnan(fl[i - 1])) else fl[i - 1]
        if np.isnan(direction[i - 1]):
            direction[i] = 1 if c[i] > fu[i] else -1
        elif direction[i - 1] == 1:
            direction[i] = -1 if c[i] < fl[i] else 1
        else:
            direction[i] = 1 if c[i] > fu[i] else -1
    return pd.Series(direction, index=d.index)


def _hysteresis(on: np.ndarray, off: np.ndarray) -> np.ndarray:
    """State that turns on when `on` is true and stays on until `off` is true."""
    state, cur = np.zeros(len(on), dtype=bool), False
    for i in range(len(on)):
        cur = (cur and not off[i]) or bool(on[i])
        state[i] = cur
    return state


def apply(d: pd.DataFrame, cfg) -> pd.DataFrame:
    """Overwrite long_entry / short_entry / cross_up / cross_down for the configured strategy (ema = leave as is)."""
    s = getattr(cfg, "strategy", "ema")
    if s == "ema":
        return d
    c, atr_ok = d["close"], d["atr"].notna() & d["ema_trend"].notna()
    bull_trend, bear_trend = c > d["ema_trend"], c < d["ema_trend"]
    d["adx"] = adx(d)
    if s == "donchian":
        hi = d["high"].rolling(cfg.channel_entry).max().shift(1)       # previous N candles, never this one
        lo = d["low"].rolling(cfg.channel_entry).min().shift(1)
        out_lo = d["low"].rolling(cfg.channel_exit).min().shift(1)
        out_hi = d["high"].rolling(cfg.channel_exit).max().shift(1)
        trending = d["adx"] >= cfg.adx_min
        d["long_entry"] = (c > hi) & bull_trend & trending & atr_ok
        d["short_entry"] = (c < lo) & bear_trend & trending & atr_ok
        d["cross_down"] = (c < out_lo) & out_lo.notna()                  # exit a long
        d["cross_up"] = (c > out_hi) & out_hi.notna()                    # exit a short
    elif s == "supertrend":
        st = supertrend(d, cfg.st_period, cfg.st_mult)
        prev = st.shift(1)
        d["cross_up"] = (st == 1) & (prev == -1)
        d["cross_down"] = (st == -1) & (prev == 1)
        d["long_entry"] = d["cross_up"] & bull_trend & atr_ok
        d["short_entry"] = d["cross_down"] & bear_trend & atr_ok
    elif s == "momentum":
        ret = (c / c.shift(cfg.mom_lookback) - 1) * 100
        th = cfg.mom_enter_pct
        up_on = ((ret > th) & bull_trend).fillna(False).to_numpy()
        dn_on = ((ret < -th) & bear_trend).fillna(False).to_numpy()
        up_state = _hysteresis(up_on, (ret <= 0).fillna(False).to_numpy())
        dn_state = _hysteresis(dn_on, (ret >= 0).fillna(False).to_numpy())
        us, ds = pd.Series(up_state, index=d.index), pd.Series(dn_state, index=d.index)
        d["long_entry"] = us & ~us.shift(1, fill_value=False) & atr_ok
        d["short_entry"] = ds & ~ds.shift(1, fill_value=False) & atr_ok
        d["cross_down"] = ~us & us.shift(1, fill_value=False)             # the long turned off
        d["cross_up"] = ~ds & ds.shift(1, fill_value=False)
    else:
        raise ValueError(f"unknown strategy {s}")
    for col in ("long_entry", "short_entry", "cross_up", "cross_down"):
        d[col] = d[col].fillna(False).astype(bool)
    if getattr(cfg, "spot", False):
        d["short_entry"] = False
    return d
