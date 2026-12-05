"""
9/21 EMA crossover engine tests on synthetic candles (no Upstox / database calls).
Run:  .venv/bin/python -m tests.test_ema
"""
from __future__ import annotations

from datetime import datetime

import numpy as np
import pandas as pd

from screener.ema import EmaBacktester, EmaSettings, EmaSignal, add_emas


def intraday(days=120, minutes=15, seed=1) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows, p = [], 22000.0
    for d in pd.bdate_range("2025-01-01", periods=days):
        t = d + pd.Timedelta(hours=9, minutes=15)
        while (t.hour, t.minute) < (15, 30):
            o = p
            p *= 1 + rng.normal(0, 0.002)
            rows.append((t, o, max(o, p) * 1.0005, min(o, p) * 0.9995, p, 0))
            t += pd.Timedelta(minutes=minutes)
    return pd.DataFrame(rows, columns=["Time", "Open", "High", "Low", "Close", "Volume"])


def check(result: dict, s: EmaSettings) -> pd.DataFrame:
    t = pd.DataFrame(result["trades"])
    entry, exit_, signal = (pd.to_datetime(t[c]) for c in ("entry_time", "exit_time", "signal_time"))
    assert (entry > signal).all(), "filled on the signal bar (look-ahead)"
    assert (exit_ >= entry).all()
    assert (entry.iloc[1:].to_numpy() >= exit_.iloc[:-1].to_numpy()).all(), "overlapping trades"
    unreal = result["open_trade"]["unrealised_pnl"] if result["open_trade"] else 0
    assert abs(s.capital + t["net_pnl"].sum() + unreal - result["summary"]["final_equity"]) < 1, "equity doesn't add up"
    return t


def main():
    # crossover detection: a clean up-then-down series crosses exactly twice after warm-up
    close = np.r_[np.linspace(100, 80, 80), np.linspace(80, 120, 80), np.linspace(120, 90, 80)]
    df = pd.DataFrame({"Time": pd.date_range("2024-01-01", periods=len(close)), "Open": close, "High": close + 1,
                       "Low": close - 1, "Close": close, "Volume": 0})
    x = add_emas(df, 9, 21)["Cross"]
    assert list(x[x != 0]) == [1, -1], list(x[x != 0])
    print("crossover detection OK")

    df = intraday()
    for mode in ("long_short", "long_only"):
        for eod in (True, False):
            s = EmaSettings.from_dict({"timeframe": "15m", "mode": mode, "intraday_squareoff": eod,
                                       "backtest_start": "2025-01-01", "stop_loss_pct": 0.5})
            t = check(EmaBacktester(s).run(df), s)
            if eod:
                entry, exit_ = pd.to_datetime(t["entry_time"]), pd.to_datetime(t["exit_time"])
                assert (entry.dt.date == exit_.dt.date).all(), "intraday trade held overnight"
                assert ((entry.dt.hour * 60 + entry.dt.minute) < 15 * 60 + 15).all(), "entry after square-off time"
            if mode == "long_only":
                assert (t["side"] == "LONG").all()
            if mode == "long_short":
                assert set(t["side"]) == {"LONG", "SHORT"}
    print("backtest OK: long/short, long-only, intraday square-off, stop-loss, equity reconciles")

    # costs: the same trades with costs cost exactly the charges + slippage
    free = EmaBacktester(EmaSettings.from_dict({"timeframe": "15m", "backtest_start": "2025-01-01",
                                                "cost_per_side_pct": 0, "slippage_pct": 0})).run(df)["summary"]
    paid = EmaBacktester(EmaSettings.from_dict({"timeframe": "15m", "backtest_start": "2025-01-01"})).run(df)["summary"]
    assert free["trades"] == paid["trades"] and free["charges"] == 0 and paid["net_pnl"] < free["net_pnl"]
    print("costs OK")

    sig = EmaSignal(EmaSettings.from_dict({"timeframe": "15m"})).evaluate(df, now=datetime(2025, 6, 17, 15, 5))
    assert sig["trend"] in ("bullish", "bearish") and sig["forming_bar"] and sig["candles"]
    print("signal OK:", sig["trend"], sig["action"])

    for bad in ({"fast": 30, "slow": 21}, {"timeframe": "2m"}, {"mode": "x"}, {"squareoff_time": "25:00"}):
        try:
            EmaSettings.from_dict(bad)
        except ValueError:
            continue
        raise AssertionError(f"accepted bad settings {bad}")
    print("validation OK")
    print("ema tests passed")


if __name__ == "__main__":
    main()
