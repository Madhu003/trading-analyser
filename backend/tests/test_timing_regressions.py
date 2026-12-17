"""Timing bugs that cost real trades: candle caches at the boundary, 'seen' bookkeeping, entry cut-offs, crypto candle due-ness.

Each test pins one behaviour that silently skipped a trade (or could) so it fails in CI instead of in the market.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from screener import ema as ema_mod
from screener.autopilot import AutoPilot, PlanConfig, PlanStatus
from screener.constants import IST, ORDER_MODE_PAPER
from screener.ema import TIMEFRAMES, CandleSource, EmaSettings, EmaSignal, add_emas
from screener.paper import PaperAccount, TradingMode
from tests.test_autopilot import NIFTY, TCS, FakeMarket, armed, at, plan, settings


@pytest.fixture
def paper(repos):
    TradingMode.set(repos, ORDER_MODE_PAPER)
    PaperAccount(repos).reset(100_000)
    return repos


# ───────────────────────────────────────────── the candle cache at the candle boundary
class _Clock:
    def __init__(self, monkeypatch, start: datetime):
        self.now = start
        clock = self

        class DT(datetime):
            @classmethod
            def now(cls, tz=None):
                return clock.now
        monkeypatch.setattr(ema_mod, "datetime", DT)
        monkeypatch.setattr(ema_mod.time, "time", lambda: clock.now.timestamp())


def _src(candles_by_call):
    """A CandleSource whose Upstox intraday call returns candles_by_call[n] on the n-th call."""
    calls = []

    class Src(CandleSource):
        def _client(self):
            def intraday(key, unit, interval):
                n = len(calls)
                calls.append(1)
                return SimpleNamespace(data=SimpleNamespace(candles=candles_by_call[min(n, len(candles_by_call) - 1)]))
            api = SimpleNamespace(get_intra_day_candle_data=intraday)
            sdk = SimpleNamespace(HistoryV3Api=lambda _a: api)
            return sdk, object()
    return Src(None), calls


def _candle(hm, close):
    h, m = hm
    return [f"2026-12-16T{h:02d}:{m:02d}:00+05:30", close, close + 1, close - 1, close, 1000, 0]


@pytest.mark.parametrize("tf", ["5m", "15m"])
def test_candles_fetched_before_the_boundary_are_refetched_after_it(monkeypatch, tf):
    CandleSource._cache.clear()
    step = TIMEFRAMES[tf]["interval"]
    boundary = datetime(2026, 12, 16, 9, 15, tzinfo=IST) + timedelta(minutes=step)
    clock = _Clock(monkeypatch, boundary - timedelta(seconds=10))
    partial = [_candle((9, 15), 25_830.0)]
    final = [_candle((9, 15), 25_812.2)]
    src, calls = _src([partial, final])
    df1 = src.today("K", tf)
    assert df1["Close"].iloc[-1] == 25_830.0
    clock.now = boundary - timedelta(seconds=5)
    src.today("K", tf)
    assert len(calls) == 1, "within the same candle the 30 s cache is still used (no API hammering)"
    clock.now = boundary + timedelta(seconds=8)
    df2 = src.today("K", tf)
    assert len(calls) == 2 and df2["Close"].iloc[-1] == 25_812.2, "the finished candle must be fetched, not the half-formed one"
    CandleSource._cache.clear()


def test_cache_is_still_used_inside_a_candle(monkeypatch):
    CandleSource._cache.clear()
    clock = _Clock(monkeypatch, datetime(2026, 12, 16, 10, 2, 0, tzinfo=IST))
    src, calls = _src([[_candle((9, 45), 25_800.0)]])
    src.today("K", "15m")
    clock.now += timedelta(seconds=20)
    src.today("K", "15m")
    assert len(calls) == 1
    clock.now += timedelta(seconds=15)       # TTL (30 s) over
    src.today("K", "15m")
    assert len(calls) == 2
    CandleSource._cache.clear()


def test_boundary_is_zero_before_the_open_and_for_daily_candles(monkeypatch):
    _Clock(monkeypatch, datetime(2026, 12, 16, 8, 0, tzinfo=IST))
    assert CandleSource._boundary(TIMEFRAMES["15m"]) == 0.0
    _Clock(monkeypatch, datetime(2026, 12, 16, 11, 0, tzinfo=IST))
    assert CandleSource._boundary(TIMEFRAMES["day"]) == 0.0 if "day" in TIMEFRAMES else True
    b = CandleSource._boundary(TIMEFRAMES["15m"])
    assert datetime.fromtimestamp(b, IST) == datetime(2026, 12, 16, 11, 0, tzinfo=IST)


# ───────────────────────────────────────────── the engine's per-candle bookkeeping
def test_a_signal_from_an_older_candle_does_not_use_up_the_new_candle(paper):
    """First check right after the boundary still sees yesterday's bar; the crossover on the new bar must still be acted on."""
    m = FakeMarket()
    pilot, p = armed(paper, m)
    m.set_signal(TCS, "bearish", "09:00", fresh=False)          # stale: data hasn't caught up
    pilot.tick(at("09:30"))
    m.set_signal(TCS, "bullish", "09:30", fresh=True)           # the finished 09:30 candle arrives
    out = pilot.tick(at("09:46"))
    assert any("Bought" in x for x in out), out


def test_each_candle_is_judged_once_so_a_signal_never_double_buys(paper):
    m = FakeMarket()
    pilot, p = armed(paper, m)
    m.set_signal(TCS, "bullish", "09:30")
    for t in ("09:46", "09:47", "09:48", "09:55"):
        pilot.tick(at(t))
    assert len(pilot.positions(p["id"])) == 1


def test_entry_cutoff_is_inclusive_of_the_last_entry_minute(paper):
    m = FakeMarket()
    pilot, p = armed(paper, m, plan(last_entry_time="14:30"))
    m.set_signal(TCS, "bullish", "14:00")
    pilot.tick(at("14:30"))
    assert pilot.positions(p["id"]) == [], "a signal at exactly the last-entry time is refused (documented rule)"


def test_an_entry_one_minute_before_the_cutoff_is_taken(paper):
    m = FakeMarket()
    pilot, p = armed(paper, m, plan(last_entry_time="14:30"))
    m.set_signal(TCS, "bullish", "14:00")
    out = pilot.tick(at("14:29"))
    assert any("Bought" in x for x in out)


def test_plan_ends_at_square_off_even_with_no_signals(paper):
    m = FakeMarket()
    pilot, p = armed(paper, m)
    pilot.tick(at("09:31"))
    pilot.tick(at("15:10"))
    assert pilot.today(at("15:11"))["status"] == PlanStatus.DONE


def test_a_failing_signal_feed_is_logged_not_swallowed(paper):
    m = FakeMarket()                       # no signals set -> signal() raises
    pilot, p = armed(paper, m)
    pilot.tick(at("09:31"))
    msgs = [e["message"] for e in paper.plans.events(p["id"])]
    assert any(x.startswith("No signal for TCS") for x in msgs), msgs


def test_paused_plan_takes_no_entry_but_still_runs_exits(paper):
    m = FakeMarket()
    pilot, p = armed(paper, m)
    m.set_signal(TCS, "bullish", "09:25")
    pilot.tick(at("09:31"))
    pilot.pause(p["id"], True)
    m.prices[TCS["key"]] = 980.0
    out = pilot.tick(at("09:35"))
    assert any("Stop-loss" in x for x in out)
    m.set_signal(TCS, "bullish", "09:45")
    pilot.tick(at("09:51"))
    assert len([x for x in pilot.positions(p["id"]) if x["status"] != "CLOSED"]) == 0


# ───────────────────────────────────────────── EMA signal maths
def _ema_df(closes, start="2026-12-14 09:15", minutes=15):
    t0 = pd.Timestamp(start)
    return pd.DataFrame({"Time": [t0 + pd.Timedelta(minutes=minutes * i) for i in range(len(closes))], "Open": closes,
                         "High": [c + 1 for c in closes], "Low": [c - 1 for c in closes], "Close": closes, "Volume": 1})


def _cfg():
    return EmaSettings.from_dict({"instrument_key": "K", "symbol": "X", "timeframe": "15m", "fast": 9, "slow": 21, "mode": "long_short"})


def test_a_forming_candle_never_produces_a_signal():
    closes = list(np.linspace(100, 90, 80)) + list(np.linspace(90, 130, 12))
    df = _ema_df(closes)
    last = df["Time"].iloc[-1]
    inside = (last + pd.Timedelta(minutes=7)).to_pydatetime()
    r = EmaSignal(_cfg()).evaluate(df, now=inside)
    assert r["forming_bar"] and r["bar_time"] != last.strftime("%Y-%m-%dT%H:%M")
    done = (last + pd.Timedelta(minutes=15, seconds=1)).to_pydatetime()
    assert not EmaSignal(_cfg()).evaluate(df, now=done)["forming_bar"]


def test_fresh_cross_only_on_the_bar_where_it_happens():
    closes = list(np.linspace(100, 90, 60)) + list(np.linspace(90, 120, 40))
    d = add_emas(_ema_df(closes), 9, 21)
    idx = d.index[d["Cross"] > 0]
    assert len(idx) >= 1
    i = idx[0]
    df = _ema_df(closes)[: i + 1]
    now = (df["Time"].iloc[-1] + pd.Timedelta(minutes=15, seconds=1)).to_pydatetime()
    assert EmaSignal(_cfg()).evaluate(df, now=now)["fresh_cross"] is True
    df2 = _ema_df(closes)[: i + 2]
    now2 = (df2["Time"].iloc[-1] + pd.Timedelta(minutes=15, seconds=1)).to_pydatetime()
    assert EmaSignal(_cfg()).evaluate(df2, now=now2)["fresh_cross"] is False


def test_the_cross_does_not_depend_on_how_much_history_was_fetched():
    """The bot loads ~25 days, the UI other windows: a clear crossover must show in both."""
    closes = list(np.linspace(100, 80, 150)) + list(np.linspace(80, 140, 60))
    full = add_emas(_ema_df(closes), 9, 21)
    short = add_emas(_ema_df(closes).iloc[60:].reset_index(drop=True), 9, 21)
    up_full = set(full.loc[full["Cross"] > 0, "Time"])
    up_short = set(short.loc[short["Cross"] > 0, "Time"])
    assert up_full & up_short, "a clear crossover is found whatever the window"


def test_too_few_candles_is_an_error_not_a_silent_no_signal():
    with pytest.raises(ValueError):
        EmaSignal(_cfg()).evaluate(_ema_df([100.0] * 20), now=datetime(2026, 12, 14, 15, 0))


# ───────────────────────────────────────────── crypto candle timing
def _bot(repos, strategy="donchian"):
    from crypto.bot import CryptoBot, StateStore
    return CryptoBot(StateStore(repos, strategy))


@pytest.mark.parametrize("secs_after,expected", [(0, False), (1, False), (3, True), (3000, True)])
def test_crypto_bot_is_due_only_after_the_candle_closed_and_the_delay(repos, secs_after, expected):
    bot = _bot(repos)
    bar = 4 * 3600
    now = math.floor(1_797_000_000 / bar) * bar + secs_after
    st = {"running": True, "config": {"strategy": "donchian", "symbols": ["BTCUSDT"], "timeframe": "4h"}, "last_candle": {}}
    assert bot.due(st, now) is expected


def test_crypto_bot_is_not_due_again_for_a_candle_it_already_did(repos):
    from crypto.bot import _iso
    bot = _bot(repos)
    bar = 4 * 3600
    now = math.floor(1_797_000_000 / bar) * bar + 30
    done = _iso(bot.last_closed_open(now, bar))
    st = {"running": True, "config": {"strategy": "donchian", "symbols": ["BTCUSDT"], "timeframe": "4h"}, "last_candle": {"BTCUSDT": done}}
    assert not bot.due(st, now)
    st["config"]["symbols"] = ["BTCUSDT", "ETHUSDT"]          # a coin that is behind makes the bot due again
    assert bot.due(st, now)
    assert not bot.due({**st, "running": False}, now)


def test_crypto_wake_time_is_just_after_the_next_close():
    from crypto.bot import CANDLE_CLOSE_DELAY_S, CryptoBot
    bar = 4 * 3600
    t = 1_797_000_123
    w = CryptoBot.next_wake(t, bar)
    assert w % bar == CANDLE_CLOSE_DELAY_S and 0 < w - t <= bar + CANDLE_CLOSE_DELAY_S


def test_each_strategy_bot_keeps_its_own_state(repos):
    from crypto.bot import StateStore
    StateStore(repos, "donchian").update(lambda st: st.update(running=True, marker="d"))
    StateStore(repos, "supertrend").update(lambda st: st.update(marker="s"))
    assert StateStore(repos, "donchian").load()["marker"] == "d" and StateStore(repos, "supertrend").load()["marker"] == "s"
    assert StateStore(repos, "momentum").load().get("running") in (None, False)
    assert StateStore(repos).load().get("marker") is None, "the legacy 9/21 EMA key is untouched"
