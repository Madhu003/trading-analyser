"""The optional breakout rules: market filter, volume / trend filters, EMA and % trailing exits, time stop."""
import numpy as np
import pandas as pd
import pytest

from screener.backtest import Backtester
from screener.settings import Settings
from screener.strategy import BreakoutStrategy

START = "2018-06-01"


def _daily(close: np.ndarray, volume: np.ndarray | None = None, sym: str = "AAA") -> pd.DataFrame:
    dates = pd.bdate_range("2017-01-02", periods=len(close))
    return pd.DataFrame({"Date": dates, "Symbol": sym, "Open": close, "High": close * 1.005, "Low": close * 0.995,
                         "Close": close, "Volume": volume if volume is not None else np.full(len(close), 1e6)})


def _path() -> np.ndarray:
    """Flat for ~18 months, a steady 40% rally, then a slide back."""
    flat = 100 + np.sin(np.arange(380) / 5)          # ends inside the backtest window
    up = np.linspace(101, 140, 80)
    down = np.linspace(140, 105, 60)
    return np.concatenate([flat, up, down])


def _run(daily: pd.DataFrame, market: pd.Series | None = None, **kw) -> dict:
    s = Settings(**{"backtest_start": START, "backtest_end": "2019-12-31", "cost_per_side_pct": 0, **kw})
    s.validate()
    st = BreakoutStrategy(s)
    return Backtester(s).run(daily, st.bars(daily), None, market)


def _reasons(r: dict) -> list[str]:
    return list(r["trades"]["exit_reason"]) if len(r["trades"]) else []


def test_default_rules_unchanged():
    s = Settings()
    assert (s.trail_mode, s.market_filter, s.trend_filter, s.min_volume_ratio, s.time_stop_min_gain_pct) == \
        ("low", "off", False, 0.0, None)


def test_ema_exit_sells_on_close_below_ema():
    r = _run(_daily(_path()), trail_mode="ema", trail_ema_days=20, target_action="hold")
    assert "EMA Exit" in _reasons(r)
    t = r["trades"].iloc[0]
    assert t["exit_price"] < 140 and t["pnl"] > 0       # rode most of the rally, out on the way down


def test_pct_trailing_stop_follows_the_peak():
    r = _run(_daily(_path()), trail_mode="pct", trail_pct=10, target_action="hold")
    t = r["trades"].iloc[0]
    assert t["exit_reason"].startswith("TSL Hit")
    assert t["exit_price"] == pytest.approx(140 * 1.005 * 0.9, rel=0.01)


def test_market_filter_blocks_new_buys():
    d = _daily(_path())
    off = pd.Series(False, index=pd.to_datetime(d["Date"]))
    assert _run(d)["summary"]["closed_trades"] + _run(d)["summary"]["open_positions"] > 0
    blocked = _run(d, off, market_filter="universe")
    assert blocked["summary"]["closed_trades"] == 0 and blocked["summary"]["open_positions"] == 0
    assert blocked["summary"]["market_blocked_bars"] > 0


def test_market_regime_uses_index_or_falls_back():
    d = _daily(_path())
    s = Settings(market_filter="nifty50", market_ema_days=50)
    allowed, state = BreakoutStrategy(s).market_regime(d, d[["Date", "Close"]])
    assert state["index"] == "NIFTY 50" and allowed.dtype == bool
    _, state = BreakoutStrategy(s).market_regime(d, None)
    assert state["used"] == "universe" and "unavailable" in state["note"]
    assert BreakoutStrategy(Settings()).market_regime(d)[0] is None


def test_volume_filter_needs_a_volume_surge():
    c = _path()
    quiet = _run(_daily(c), min_volume_ratio=1.5)
    assert quiet["summary"]["signals_total"] == 0
    vol = np.full(len(c), 1e6)
    vol[380:400] = 3e6                                   # heavy volume as the breakout starts
    loud = _run(_daily(c, vol), min_volume_ratio=1.5)
    assert loud["summary"]["signals_total"] > 0


def test_trend_filter_and_liquidity_floor():
    c = _path()
    df = BreakoutStrategy(Settings(trend_filter=True)).bars(_daily(c))
    assert df["BreakoutOnly"].sum() >= df["Signal"].sum()
    assert _run(_daily(c), min_turnover_cr=10_000)["summary"]["signals_total"] == 0   # ₹1 Cr/day < ₹10,000 Cr
    assert _run(_daily(c), min_price=500)["summary"]["signals_total"] == 0


def test_time_stop_keeps_winners_sells_laggards():
    c = _path()
    keep = _run(_daily(c), time_stop_days=20, time_stop_min_gain_pct=3, target_action="hold")
    assert "Time Stop" not in _reasons(keep)             # +3% within 20 days: held
    always = _run(_daily(c), time_stop_days=20, target_action="hold")
    assert "Time Stop" in _reasons(always)


def test_atr_stop_sets_the_initial_stop():
    r = _run(_daily(_path()), atr_stop_mult=2, target_action="hold", trail_mode="ema", trail_ema_days=20)
    t = r["trades"].iloc[0]
    assert t["entry_price"] * 0.9 < t["initial_sl"] < t["entry_price"]   # ~2 x ATR, far tighter than 30%


@pytest.mark.parametrize("bad", [{"trail_mode": "x"}, {"market_filter": "x"}, {"trail_pct": 0}, {"min_volume_ratio": -1}])
def test_bad_rule_values_rejected(bad):
    with pytest.raises(ValueError):
        Settings(**bad).validate()


def test_blank_time_stop_floor_switches_it_off(monkeypatch):
    s = Settings.load({"time_stop_min_gain_pct": 3})
    assert s.time_stop_min_gain_pct == 3
    assert Settings.load({"time_stop_min_gain_pct": ""}).time_stop_min_gain_pct is None
