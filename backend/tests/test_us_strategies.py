"""US systems: rules, no look-ahead, fees / minimum orders, and the backtester's fills (all on seeded synthetic bars)."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from us import backtest as B
from us import strategies as S


def daily(n=400, seed=0, start=100.0, drift=0.0005, vol=0.01, volume=2e6, end="2024-12-31") -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    c = start * np.exp(np.cumsum(rng.normal(drift, vol, n)))
    o = np.r_[start, c[:-1]] * (1 + rng.normal(0, 0.002, n))
    t = pd.bdate_range(end=end, periods=n)
    return pd.DataFrame({"Time": t, "Open": o, "High": np.maximum(o, c) * 1.003, "Low": np.minimum(o, c) * 0.997, "Close": c,
                         "Volume": volume})


def ramp(n=300, start=100.0, step=0.2, volume=2e6, last_volume=None, end="2024-12-31") -> pd.DataFrame:
    c = start + step * np.arange(n)
    v = np.full(n, volume)
    if last_volume:
        v[-1] = last_volume
    return pd.DataFrame({"Time": pd.bdate_range(end=end, periods=n), "Open": c, "High": c * 1.001, "Low": c * 0.999, "Close": c, "Volume": v})


def from_closes(closes, end="2024-12-31", opens=None) -> pd.DataFrame:
    c = np.asarray(closes, float)
    o = c if opens is None else np.asarray(opens, float)
    return pd.DataFrame({"Time": pd.bdate_range(end=end, periods=len(c)), "Open": o, "High": np.maximum(o, c) * 1.001,
                         "Low": np.minimum(o, c) * 0.999, "Close": c, "Volume": 1e6})


# ───────────────────────────────────────────────────────────── config
def test_config_validation_and_registry():
    for cls, bad in [(S.W52Config, {"near_pct": 0}), (S.W52Config, {"position_pct": 60}), (S.W52Config, {"hard_stop_pct": 1}),
                     (S.W52Config, {"max_positions": 0}), (S.DualConfig, {"top_n": 9}), (S.DualConfig, {"rebalance": "daily"}),
                     (S.DualConfig, {"min_change_pct": 80}), (S.OrbConfig, {"range_min": 33}), (S.OrbConfig, {"rr": 0}),
                     (S.OrbConfig, {"max_loss_pct": 10}), (S.Rsi2Config, {"entry_rsi": 50}), (S.Rsi2Config, {"max_hold_days": 0}),
                     (S.Rsi2Config, {"nonsense": 1})]:
        with pytest.raises(ValueError):
            cls.from_dict(bad)
    assert set(S.US_SYSTEMS) == {"us_52w", "us_dual", "us_orb", "us_rsi2"}
    for sid, s in S.US_SYSTEMS.items():
        assert s["kind"] in ("swing", "rotation", "intraday", "meanrev") and s["label"] and s["about"]
        assert S.make_config(sid, s["defaults"]).public() == s["defaults"]
    assert S.US_SYSTEMS["us_dual"]["defaults"]["symbols"] == ["SPY", "QQQ", "TLT", "GLD"]
    assert S.make_config("us_rsi2", {"symbols": ["SPY"]}).symbols == ("SPY",)
    with pytest.raises(ValueError):
        S.make_config("nope")


# ───────────────────────────────────────────────────────────── indicators
def test_rsi_wilder_matches_hand_computation():
    r = S.rsi_wilder(pd.Series([10, 11, 12, 11, 10, 10.0]), 2)
    assert r.iloc[:2].isna().all()
    # changes +1 +1 -1 -1 0: avg gain/loss 1/0 -> 100; (0.5, 0.5) -> 50; (0.25, 0.75) -> 25; (0.125, 0.375) -> 25
    assert list(r.iloc[2:].round(6)) == [100.0, 50.0, 25.0, 25.0]


# ───────────────────────────────────────────────────────────── us_52w
def test_52w_no_lookahead():
    cfg = S.W52Config()
    d = daily(400, seed=1)
    full = S.features_52w(d, cfg)
    for k in (260, 300, 399):
        part = S.features_52w(d.iloc[:k], cfg)
        pd.testing.assert_frame_equal(full.iloc[:k].reset_index(drop=True), part.reset_index(drop=True))
    d2 = d.copy()
    d2.loc[d2.index[350:], ["Open", "High", "Low", "Close", "Volume"]] *= 3
    pd.testing.assert_frame_equal(full.iloc[:350], S.features_52w(d2, cfg).iloc[:350])


def test_52w_entry_rules_and_sizing():
    cfg = S.W52Config()
    good = ramp(last_volume=5e6)
    out = S.scan({"AAA": good}, {}, 20_000, cfg)
    assert [b["symbol"] for b in out["buys"]] == ["AAA"]
    assert out["buys"][0]["usd"] == 3000.0 and out["buys"][0]["ref_price"] == good["Close"].iloc[-1]   # 15% cap < 20% equal weight
    assert S.scan({"AAA": ramp(last_volume=2e6)}, {}, 20_000, cfg)["buys"] == []                       # volume < 1.2x
    assert S.scan({"AAA": ramp(volume=1e4, last_volume=5e4)}, {}, 20_000, cfg)["buys"] == []           # dollar volume < $50M
    assert S.scan({"AAA": good}, {}, 5_000, cfg)["buys"] == []                                          # 15% of 5k = 750 < min order
    assert S.scan({"AAA": good}, {"AAA": {"entry": 150, "qty": 1}}, 20_000, cfg)["buys"] == []          # already held
    far = ramp(last_volume=5e6)
    far.loc[far.index[-1], ["Close", "Open"]] = far["Close"].iloc[-2] * 0.97                            # 3% off the high
    assert S.scan({"AAA": far}, {}, 20_000, cfg)["buys"] == []
    down = from_closes(np.r_[np.linspace(300, 100, 250), np.linspace(100, 110, 50)])                    # below its 200d SMA
    down["Volume"] = 1e8
    assert S.scan({"AAA": down}, {}, 20_000, cfg)["buys"] == []


def test_52w_ranking_and_slots():
    cfg = S.W52Config(max_positions=2)
    fast, slow = ramp(step=0.5, last_volume=5e6), ramp(step=0.2, last_volume=5e6)
    out = S.scan({"SLOW": slow, "FAST": fast}, {"X": {"entry": 1, "qty": 1}}, 20_000, cfg)
    assert [b["symbol"] for b in out["buys"]] == ["FAST"]       # one free slot goes to the best 6-month return


def test_52w_exits():
    cfg = S.W52Config()
    base = ramp(n=300)
    last = float(base["Close"].iloc[-1])
    assert S.scan({"A": base}, {"A": {"entry": last * 0.9, "qty": 1}}, 10_000, cfg)["sells"] == []            # healthy trend: hold
    hard = S.scan({"A": base}, {"A": {"entry": last / 0.89, "qty": 1}}, 10_000, cfg)["sells"]
    assert hard and hard[0]["reason"].startswith("Hard stop")                                                # close < entry - 10%
    stop = S.scan({"A": base}, {"A": {"entry": last / 0.92, "qty": 1}}, 10_000, cfg)["sells"]
    assert stop and stop[0]["reason"].startswith("Trailing")                                                 # below entry - 7%
    drop = base.copy()
    drop.loc[drop.index[-1], "Close"] = last * 0.97                                                          # closes under the 20d EMA
    s = S.scan({"A": drop}, {"A": {"entry": last * 0.8, "qty": 1}}, 10_000, cfg)["sells"]
    assert s and s[0]["reason"].startswith("Trailing")


# ───────────────────────────────────────────────────────────── us_dual
def etfs(trends: dict, n=300) -> dict:
    return {s: from_closes(100 * np.exp(np.linspace(0, g, n)) * (1 + 0.001 * np.sin(np.arange(n)))) for s, g in trends.items()}


def test_dual_picks_top_n_and_cash_fills_the_rest():
    d = etfs({"SPY": 0.30, "QQQ": 0.50, "TLT": -0.2, "GLD": -0.1, "SGOV": 0.01})
    t = pd.Timestamp("2024-12-31")
    w = S.target_weights(d, t, S.DualConfig())
    assert w == {"QQQ": 0.5, "SPY": 0.5}
    one = S.target_weights(d, t, S.DualConfig(top_n=1))
    assert one == {"QQQ": 1.0}
    d["SPY"] = etfs({"SPY": -0.3})["SPY"]
    w = S.target_weights(d, t, S.DualConfig())
    assert w == {"QQQ": 0.5, "SGOV": 0.5}


def test_dual_goes_to_cash_when_all_scores_negative_and_falls_back_to_shv():
    d = etfs({"SPY": -0.3, "QQQ": -0.2, "TLT": -0.1, "GLD": -0.05, "SGOV": 0.01, "SHV": 0.01})
    t = pd.Timestamp("2024-12-31")
    assert S.target_weights(d, t, S.DualConfig()) == {"SGOV": 1.0}
    del d["SGOV"]
    assert S.target_weights(d, t, S.DualConfig()) == {"SHV": 1.0}
    assert S.target_weights({k: v for k, v in d.items() if k != "SHV"}, t, S.DualConfig()) == {}


def test_dual_needs_trend_not_just_positive_score_and_ignores_future():
    up_then_dip = np.r_[np.linspace(100, 200, 250), np.linspace(200, 150, 50)]     # 6m return > 0? the dip sits under its SMA
    d = {"SPY": from_closes(up_then_dip), "QQQ": from_closes(np.linspace(100, 90, 300)), "TLT": from_closes(np.linspace(100, 90, 300)),
         "GLD": from_closes(np.linspace(100, 90, 300)), "SGOV": from_closes(np.linspace(100, 101, 300))}
    t = d["SPY"]["Time"].iloc[-1]
    base = S.target_weights(d, t, S.DualConfig(top_n=1))
    fut = {k: v.copy() for k, v in d.items()}
    fut["SPY"] = pd.concat([fut["SPY"], from_closes(np.linspace(150, 400, 40), end="2025-03-01")])
    assert S.target_weights(fut, t, S.DualConfig(top_n=1)) == base                  # bars after `today` never matter


def test_dual_rebalance_days():
    m, w = S.DualConfig(), S.DualConfig(rebalance="weekly")
    assert S.is_rebalance_day("2024-02-01", "2024-01-31", m) and not S.is_rebalance_day("2024-02-02", "2024-02-01", m)
    assert S.is_rebalance_day("2024-01-02", None, m)
    assert S.is_rebalance_day("2024-02-05", "2024-02-02", w) and not S.is_rebalance_day("2024-02-07", "2024-02-06", w)


def test_dual_rebalance_orders_band_min_order_sells_first():
    cfg = S.DualConfig()
    o = S.rebalance_orders({"SPY": 0.5, "QQQ": 0.5}, {"TLT": 3000.0, "SPY": 5000.0}, 10_000, cfg)
    assert [(x["symbol"], x["side"]) for x in o] == [("TLT", "SELL"), ("QQQ", "BUY")]       # SPY already on target; sells first
    # 4% off target is inside the 10% band; 15% off trades
    assert S.rebalance_orders({"SPY": 0.5}, {"SPY": 4800.0}, 10_000, cfg) == []
    assert S.rebalance_orders({"SPY": 0.5}, {"SPY": 4000.0}, 10_000, cfg)[0]["usd"] == 1000.0
    # a new position below the minimum is skipped; a full exit of a small holding always happens
    assert S.rebalance_orders({"SPY": 0.05}, {}, 10_000, cfg) == []
    assert S.rebalance_orders({}, {"SPY": 300.0}, 10_000, cfg)[0]["side"] == "SELL"
    assert S.rebalance_orders({"SPY": 1.0}, {"SPY": 9500.0}, 10_000, cfg) == []


# ───────────────────────────────────────────────────────────── us_orb
DAY = pd.Timestamp("2024-06-04")


def session(bars: list[tuple], vols=None, day=DAY) -> pd.DataFrame:
    """bars: (open, high, low, close) from 09:30, 5-minute steps."""
    t = pd.date_range(day + pd.Timedelta(hours=9, minutes=30), periods=len(bars), freq="5min")
    a = np.array(bars, float)
    return pd.DataFrame({"Time": t, "Open": a[:, 0], "High": a[:, 1], "Low": a[:, 2], "Close": a[:, 3],
                         "Volume": vols if vols is not None else 1000.0})


def at(h, m, day=DAY):
    return day + pd.Timedelta(hours=h, minutes=m)


RANGE = [(100, 100.5, 99.5, 100.2)] * 6            # 09:30-09:55: high 100.5, low 99.5
BREAK = (100.3, 101.2, 100.2, 101.0)               # 10:00 bar closes above the range high


def test_orb_buy_on_close_above_range_high_with_levels():
    cfg = S.OrbConfig()
    df = session(RANGE + [BREAK], vols=[1000] * 6 + [1500])
    s = S.orb_signal(df, 100.0, None, cfg, at(10, 5))
    assert s["action"] == "BUY"
    assert s["stop"] == pytest.approx(max(100.0, 101.0 * 0.99)) == pytest.approx(100.0)      # midpoint 100 vs 1% cap 99.99
    assert s["target"] == pytest.approx(101.0 + 2 * (101.0 - 100.0))


def test_orb_max_loss_cap_and_filters():
    cfg = S.OrbConfig()
    wide = [(100, 105, 95, 100)] * 6 + [(100, 106, 100, 105.5)]
    s = S.orb_signal(session(wide, vols=[1000] * 7), 100.0, None, cfg, at(10, 5))
    assert s["action"] == "BUY" and s["stop"] == pytest.approx(105.5 * 0.99)                 # midpoint 100 is further than 1%
    df = session(RANGE + [BREAK], vols=[1000] * 6 + [1500])
    assert S.orb_signal(df, 102.0, None, cfg, at(10, 5))["action"] == "HOLD"                 # below the previous close
    assert S.orb_signal(df, None, None, cfg, at(10, 5))["action"] == "HOLD"                  # no previous close: no entry
    assert S.orb_signal(df, 100.0, None, cfg, at(10, 5), traded_today=True)["action"] == "HOLD"
    assert S.orb_signal(session(RANGE + [BREAK], vols=[1000] * 6 + [900]), 100.0, None, cfg, at(10, 5))["action"] == "HOLD"
    assert S.orb_signal(session(RANGE + [(100.3, 100.4, 100.0, 100.4)]), 100.0, None, cfg, at(10, 5))["action"] == "HOLD"
    assert S.orb_signal(session(RANGE[:5] + [BREAK]), 100.0, None, cfg, at(10, 0))["action"] == "HOLD"   # range still forming


def test_orb_no_lookahead_and_no_late_entries():
    cfg = S.OrbConfig()
    df = session(RANGE + [BREAK], vols=[1000] * 6 + [1500])
    # at 10:00 the 10:00 bar has not closed: it must be ignored even though it is in the frame
    assert S.orb_signal(df, 100.0, None, cfg, at(10, 0))["action"] == "HOLD"
    # a bar ending after 14:30 (last 90 minutes) is not bought; one ending exactly at 14:30 is
    flat = [(100.2, 100.4, 100.0, 100.2)]
    late = session(RANGE + flat * 54 + [BREAK], vols=[1000] * 60 + [1500])           # bar 60 starts 14:30, ends 14:35
    assert late["Time"].iloc[-1] == at(14, 30) and S.orb_signal(late, 100.0, None, cfg, at(14, 35))["action"] == "HOLD"
    edge = session(RANGE + flat * 53 + [BREAK], vols=[1000] * 59 + [1500])           # bar 59 starts 14:25, ends 14:30
    assert edge["Time"].iloc[-1] == at(14, 25) and S.orb_signal(edge, 100.0, None, cfg, at(14, 30))["action"] == "BUY"


def test_orb_exits_stop_target_flatten():
    cfg = S.OrbConfig()
    pos = {"entry": 101.0, "stop": 100.0, "target": 103.0}
    base = RANGE + [BREAK]
    assert S.orb_signal(session(base + [(101, 101.2, 99.8, 99.9)]), 100, pos, cfg, at(10, 10))["action"] == "SELL"   # closed below stop
    assert S.orb_signal(session(base + [(101, 101.2, 99.8, 100.0)]), 100, pos, cfg, at(10, 10))["action"] == "HOLD"  # equal is not "below"
    assert S.orb_signal(session(base + [(101, 103.5, 101, 103.2)]), 100, pos, cfg, at(10, 10))["action"] == "SELL"   # 2R target
    quiet = session(base + [(101, 101.2, 100.8, 101.0)] * 52)                                                       # up to 14:50
    assert S.orb_signal(quiet, 100, pos, cfg, at(14, 55))["action"] == "HOLD"
    assert S.orb_signal(quiet, 100, pos, cfg, at(15, 50))["action"] == "SELL"                                       # flatten at 15:50
    no_stops = S.orb_signal(session(base + [(101, 101.2, 98.0, 98.5)]), 100, {"entry": 101.0}, cfg, at(10, 10))
    assert no_stops["action"] == "SELL"                                                                             # derived stop


# ───────────────────────────────────────────────────────────── us_rsi2
def dip_series(n_up=260, dips=(0.1, 0.1, -4.0)):
    c = list(100 + 0.1 * np.arange(n_up))
    for d in dips:
        c.append(c[-1] + d)
    return from_closes(c)


def test_rsi2_entry_exit_rules():
    cfg = S.Rsi2Config()
    df = dip_series()
    assert S.rsi2_signal(df, None, cfg)["action"] == "BUY"
    assert S.rsi2_signal(df.iloc[:-1], None, cfg)["action"] == "HOLD"                    # before the dip is deep enough
    broken = from_closes(np.r_[np.linspace(200, 100, 250), 100 - np.cumsum([1.0, 2.5, 4.0])])   # RSI low but below the 200d SMA
    assert S.rsi2_signal(broken, None, cfg)["action"] == "HOLD"
    up = from_closes(list(df["Close"]) + [df["Close"].iloc[-1] + 5, df["Close"].iloc[-1] + 10])
    assert S.rsi2_signal(up, {"entry": float(df["Close"].iloc[-1]), "held_days": 2}, cfg)["reason"].startswith("RSI(2)")
    assert S.rsi2_signal(df, {"entry": float(df["Close"].iloc[-1]), "held_days": 3}, cfg)["action"] == "HOLD"
    assert S.rsi2_signal(df, {"entry": float(df["Close"].iloc[-1]), "held_days": 10}, cfg)["reason"].startswith("Time stop")
    assert S.rsi2_signal(df, {"entry": float(df["Close"].iloc[-1]) / 0.93, "held_days": 3}, cfg)["reason"].startswith("Stop")
    assert S.rsi2_signal(df.iloc[:10], None, cfg)["action"] == "HOLD"                    # not enough history for the 200d SMA


# ───────────────────────────────────────────────────────────── backtest
def test_fee_model_and_book_never_overspends():
    assert B.order_fee(500) == 1.0 and B.order_fee(5000) == pytest.approx(5.0) and B.order_fee(0) == 0.0
    b = B.Book(1000.0, 0.0)
    assert b.buy("A", pd.Timestamp("2024-01-02"), 10.0, 5000.0) == 10.0
    assert b.cash >= -1e-9 and b.cash < 2.0                                  # spent (nearly) everything, plus the fee, never more
    assert b.buy("B", pd.Timestamp("2024-01-02"), 10.0, 500.0) is None and b.cash >= -1e-9
    assert B.Book(2000.0, 0.0).buy("A", pd.Timestamp("2024-01-02"), 10.0, 5000.0, min_usd=2500.0) is None


def rsi2_world(seed=0):
    spy = dip_series()
    spy["Open"] = spy["Close"].shift(1).fillna(spy["Close"].iloc[0]) * 1.004          # opens differ from closes
    spy.loc[spy.index[-1], "Open"] = spy["Close"].iloc[-2] * 0.99
    tail = from_closes(list(spy["Close"].iloc[-1] + np.array([1, 3, 6, 9, 12.0])), end="2025-01-08")   # rebound -> RSI exit
    tail["Time"] = pd.bdate_range(start=spy["Time"].iloc[-1] + pd.Timedelta(days=1), periods=5)
    tail["Open"] = tail["Close"] - 0.5
    return pd.concat([spy, tail], ignore_index=True)


def test_backtest_fills_at_next_open_with_slippage_and_fees():
    spy = rsi2_world()
    r = B.backtest("us_rsi2", {"SPY": spy}, {"symbols": ["SPY"]}, start_cash=10_000, slippage_pct=0.05)
    sig_i = len(dip_series()) - 1                                  # the dip bar: signal on its close
    assert len(r["trades"]) == 1
    t = r["trades"][0]
    assert pd.Timestamp(t["entry_time"]) == spy["Time"].iloc[sig_i + 1]
    assert t["entry"] == pytest.approx(spy["Open"].iloc[sig_i + 1] * 1.0005, abs=1e-3)
    assert pd.Timestamp(t["exit_time"]) > pd.Timestamp(t["entry_time"]) and t["reason"].startswith("RSI(2)")
    ex_i = spy.index[spy["Time"] == pd.Timestamp(t["exit_time"])][0]
    assert t["exit"] == pytest.approx(spy["Open"].iloc[ex_i] * 0.9995, abs=1e-3)
    notional = t["entry"] * t["qty"]
    assert notional == pytest.approx(4500, rel=1e-3)                             # 45% of 10k
    assert t["fees"] == pytest.approx(0.001 * notional + 0.001 * t["exit"] * t["qty"], rel=1e-3)
    m = r["metrics"]
    assert m["fees_paid"] == pytest.approx(t["fees"], abs=0.01) and m["trades"] == 1
    assert r["metrics"]["buy_hold"]["symbol"] == "SPY" and r["cfg"]["symbols"] == ["SPY"]


def test_backtest_min_order_skips_small_positions():
    r = B.backtest("us_rsi2", {"SPY": rsi2_world()}, {"symbols": ["SPY"]}, start_cash=2_000)      # 45% = 900 < 1000
    assert r["trades"] == []


def test_backtest_signals_never_use_future_bars():
    d = {"SPY": daily(900, seed=3, drift=0.0004), "QQQ": daily(900, seed=4, drift=0.0004)}
    d2 = {k: v.copy() for k, v in d.items()}
    cut = d["SPY"]["Time"].iloc[700]
    for v in d2.values():
        m = v["Time"] > cut
        v.loc[m, ["Open", "High", "Low", "Close"]] *= 0.4
    for sid in ("us_rsi2", "us_52w", "us_dual"):
        a = B.backtest(sid, d, {"symbols": ["SPY", "QQQ"]} if sid == "us_rsi2" else None, end=cut)
        b = B.backtest(sid, d2, {"symbols": ["SPY", "QQQ"]} if sid == "us_rsi2" else None, end=cut)
        assert a["equity"][:-1] == b["equity"][:-1], sid          # only the forced last-bar liquidation may differ... it is the same data


def test_backtest_years_all_daily_systems_cash_never_negative_and_metrics():
    data = {"SPY": daily(1500, seed=1, drift=0.0005), "QQQ": daily(1500, seed=2, drift=0.0006), "TLT": daily(1500, seed=3, drift=0.0),
            "GLD": daily(1500, seed=4, drift=0.0002), "SGOV": daily(1500, seed=5, drift=0.0001, vol=0.0005),
            "AAA": daily(1500, seed=6, drift=0.001, volume=3e6), "BBB": daily(1500, seed=7, drift=0.0008, volume=3e6)}
    for sid in ("us_dual", "us_rsi2", "us_52w"):
        r = B.backtest(sid, data, start_cash=10_000)
        m = r["metrics"]
        assert min(e["equity"] for e in r["equity"]) > 0
        assert m["fees_paid"] >= m["trades"] * 0 and m["exposure_pct"] <= 100.0 and m["max_drawdown_pct"] <= 0
        for key in ("return_pct", "cagr_pct", "trades", "win_rate_pct", "profit_factor", "avg_hold_days", "fees_paid", "buy_hold"):
            assert key in m
        assert m["buy_hold"]["symbol"] == "SPY"
        assert all(t["qty"] > 0 for t in r["trades"])
    assert B.backtest("us_dual", data)["metrics"]["trades"] > 3


def test_backtest_dual_rotates_to_cash_when_everything_falls():
    data = {s: from_closes(100 * np.exp(np.linspace(0, -0.5, 400)) * (1 + 0.001 * np.sin(np.arange(400)))) for s in ("SPY", "QQQ", "TLT", "GLD")}
    data["SGOV"] = from_closes(np.linspace(100, 104, 400))
    r = B.backtest("us_dual", data)
    assert {t["symbol"] for t in r["trades"]} <= {"SGOV"}
    assert r["metrics"]["return_pct"] > -1.0                       # cash ETF: small cost of fees / slippage, no equity drawdown


# ORB over several days of 5-minute bars
def orb_world(days=6, symbols=("AAPL", "MSFT"), seed=0):
    out, rng = {}, np.random.default_rng(seed)
    for s_i, sym in enumerate(symbols):
        frames, price = [], 100.0 + 50 * s_i
        for k, day in enumerate(pd.bdate_range("2024-06-03", periods=days)):
            price *= 1.001
            bars, vols = [], []
            for j in range(78):
                o = price
                if j < 6:
                    c = o * (1 + rng.normal(0, 0.0005))
                    h, lo = max(o, c) * 1.002, min(o, c) * 0.998
                elif j == 6:
                    c = o * 1.012
                    h, lo = c * 1.001, o * 0.999
                else:
                    c = o * (1 + 0.0004 + rng.normal(0, 0.0003))
                    h, lo = max(o, c) * 1.0005, min(o, c) * 0.9995
                bars.append((o, h, lo, c))
                vols.append(1000 * (2 if j == 6 else 1))
                price = c
            frames.append(session(bars, vols=vols, day=day))
        out[sym] = pd.concat(frames, ignore_index=True)
    return out


def test_backtest_orb_multi_day_one_trade_per_symbol_per_day_and_flat_overnight():
    data = orb_world()
    r = B.backtest("us_orb", data, {"symbols": ["AAPL", "MSFT"]}, start_cash=20_000)
    tr = r["trades"]
    assert len(tr) >= 4
    keys = [(t["symbol"], pd.Timestamp(t["entry_time"]).date()) for t in tr]
    assert len(keys) == len(set(keys))                                         # one trade per symbol per day
    for t in tr:
        e, x = pd.Timestamp(t["entry_time"]), pd.Timestamp(t["exit_time"])
        assert e.date() == x.date() and x > e                                 # nothing held overnight
        assert e.hour * 60 + e.minute >= 600                                  # first entry fill is after the 30-minute range
        assert x.hour * 60 + x.minute <= 955
    # entry fills at the NEXT bar's open: the 10:00 bar is the breakout bar, so the fill is its open's successor 10:05
    first = min(tr, key=lambda t: t["entry_time"])
    sym = first["symbol"]
    df = data[sym]
    t5 = pd.Timestamp(first["entry_time"])
    assert t5.time() == pd.Timestamp("10:05").time()
    assert first["entry"] == pytest.approx(df.loc[df["Time"] == t5, "Open"].iloc[0] * 1.0005, rel=1e-6)
    assert r["metrics"]["exposure_pct"] < 100 and min(e["equity"] for e in r["equity"]) > 0
    assert r["equity"][-1]["equity"] == pytest.approx(20_000 + sum(t["pnl"] for t in tr), abs=0.05)


def test_backtest_orb_flatten_at_1550_when_no_stop_or_target():
    # a flat session after the breakout never hits a stop or target: the exit must be the 15:50 open
    bars, vols = [(100, 100.5, 99.5, 100.2)] * 6 + [(100.2, 100.9, 100.2, 100.8)], [1000] * 6 + [2000]
    bars += [(100.8, 100.85, 100.75, 100.8)] * 71
    vols += [1000] * 71
    prev = session([(99, 99.2, 98.8, 99)] * 78, day=DAY - pd.Timedelta(days=1))
    cur = session(bars, vols=vols)
    r = B.backtest("us_orb", {"AAPL": pd.concat([prev, cur], ignore_index=True)}, {"symbols": ["AAPL"]}, start_cash=20_000)
    assert len(r["trades"]) == 1
    t = r["trades"][0]
    assert pd.Timestamp(t["exit_time"]) == at(15, 50) and t["reason"].startswith("Flatten")
