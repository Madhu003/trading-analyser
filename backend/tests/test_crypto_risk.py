"""Crypto risk guardrails: missing-stop recovery, daily kill-switch, entry rejections, duplicate orders, step rounding."""
import math
from datetime import datetime, timezone

import pytest

from crypto import risk
from crypto.bot import _ceil_step, _floor_step, _fmt
from tests.test_crypto import FakeLive, cut_at_last, candles, now_after, started_bot, uptrend_with_pullbacks

OPEN = {"id": "p0", "symbol": "BTCUSDT", "order_type": "LONG", "status": "OPEN", "entry_price": "300", "quantity": "10",
        "leverage": "1"}


class Live(FakeLive):
    """FakeLive + the calls the guards make."""

    def __init__(self, *a, closed=None, **k):
        super().__init__(*a, **k)
        self.closed = closed or []

    def set_stop(self, pos, price, pstep):
        self.calls.append(("set_stop", pos["symbol"], price))
        self.pos[pos["symbol"]] = {**pos, "stoploss": {"price": str(price)}}
        return {"status": "OK"}

    def closed_rows(self):
        return self.closed


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds")


# ─────────────────────────────────────────────────────────────── pure rules
def test_missing_stop_and_what_to_restore():
    assert risk.missing_stop({"stoploss": None}) and risk.missing_stop({}) and risk.missing_stop({"stoploss": {"price": "0"}})
    assert not risk.missing_stop({"stoploss": {"price": "95.5"}})
    long = {"order_type": "LONG", "entry_price": "100"}
    assert risk.stop_to_restore(long, {"side": "LONG", "price": 95}) == 95
    assert risk.stop_to_restore(long, {"side": "SHORT", "price": 95}) is None, "another side: not this trade's stop"
    assert risk.stop_to_restore(long, {"side": "LONG", "price": 105}) is None, "a LONG stop above entry makes no sense"
    assert risk.stop_to_restore(long, None) is None, "a position the bot did not open: alert only"
    assert risk.stop_to_restore({"order_type": "SHORT", "entry_price": "100"}, {"side": "SHORT", "price": 104}) == 104


def test_daily_loss_breaker_math():
    assert risk.day_loss_breached(100_000, -2_000, -1_000, 3.0)          # -3.0% exactly
    assert not risk.day_loss_breached(100_000, -1_000, -1_000, 3.0)
    assert not risk.day_loss_breached(100_000, -50_000, 0, 0), "0 = off"
    assert not risk.day_loss_breached(0, -5, 0, 3.0), "no starting equity: never trips"
    pos = [{"symbol": "A", "order_type": "LONG", "entry_price": "10", "quantity": "2"},
           {"symbol": "B", "order_type": "SHORT", "entry_price": "10", "quantity": "1"}]
    assert risk.open_pnl_inr(pos, {"A": 9, "B": 12}, 100) == pytest.approx((-1 * 2 + -2 * 1) * 100)
    rows = [{"pnl": -5, "closed_at": "2026-12-13T01:00:00+00:00"}, {"pnl": -9, "closed_at": "2026-12-12T23:00:00+00:00"}, {"pnl": 4}]
    assert risk.realised_today(rows, "2026-12-13") == -5


def test_liquidity_and_cooldown():
    assert risk.liquidity_ok([100.0] * 60, 0.2)[0]
    ok, why = risk.liquidity_ok([100.0] * 59 + [5.0], 0.2)
    assert not ok and "5%" in why
    assert risk.liquidity_ok([1.0] * 5, 0.2)[0], "too little history to judge"
    now = 1_800_000_000.0
    lost = [{"symbol": "BTCUSDT", "pnl": -1, "closed_at": iso(now - 3600 * k)} for k in (1, 2, 3)]
    assert "3 losing trades" in risk.cooldown_active(lost, "BTCUSDT", now, 3600, 3, 6)
    assert risk.cooldown_active(lost, "ETHUSDT", now, 3600, 3, 6) == "", "another coin is free"
    assert risk.cooldown_active(lost, "BTCUSDT", now + 3600 * 7, 3600, 3, 6) == "", "pause is over after 6 candles"
    assert risk.cooldown_active([{"symbol": "BTCUSDT", "pnl": 5, "closed_at": iso(now - 60)}] + lost, "BTCUSDT", now, 3600, 3, 6) == ""
    assert risk.cooldown_active(lost[:2], "BTCUSDT", now, 3600, 3, 6) == "", "two losses are not three"


def test_break_even_lock():
    pos = {"order_type": "LONG", "entry_price": "100", "stoploss": {"price": "98"}}
    assert risk.break_even_stop(pos, 102.0, 98, 1.5, 0.12, 0.1) is None, "only 1R in profit"
    new = risk.break_even_stop(pos, 103.0, 98, 1.5, 0.12, 0.1)       # 1.5R = +3
    assert new == pytest.approx(100.2) and new > 100, "entry + fees, on the price step"
    assert risk.break_even_stop({**pos, "stoploss": {"price": "100.3"}}, 110, 98, 1.5, 0.12, 0.1) is None, "never loosens a stop"
    short = {"order_type": "SHORT", "entry_price": "100", "stoploss": {"price": "102"}}
    assert risk.break_even_stop(short, 97.0, 102, 1.5, 0.12, 0.1) == pytest.approx(99.8)


# ─────────────────────────────────────────────────────────────── bot behaviour
def test_missing_stop_is_put_back_only_for_a_trade_the_bot_opened():
    df = candles(uptrend_with_pullbacks())
    ex = Live(positions={"BTCUSDT": dict(OPEN), "ETHUSDT": {**OPEN, "id": "p1", "symbol": "ETHUSDT"}})
    bot, store = started_bot(df, ex, dry_run=False, symbols=["BTCUSDT", "ETHUSDT"], max_daily_loss_pct=0)
    store.update(lambda st: st.update(stops={"BTCUSDT": {"side": "LONG", "price": 285.0, "initial": 285.0}}))
    pushes = []
    bot.notify = lambda t, b: pushes.append(t)
    bot.guard(1_800_000_000)
    assert ("set_stop", "BTCUSDT", 285.0) in ex.calls, "re-placed at the recorded price"
    assert not [c for c in ex.calls if c[:2] == ("set_stop", "ETHUSDT")], "not opened by the bot: never touched"
    msgs = [e["message"] for e in store.load()["events"]]
    assert any("placed it again" in m for m in msgs) and any("NO stop-loss" in m for m in msgs)
    assert any("ETHUSDT" in t for t in pushes) and any("restored" in t for t in pushes)
    n = len(pushes)
    bot.guard(1_800_000_100)                           # the stop is back; ETH is still alerted only once
    assert len(pushes) == n


def test_daily_loss_kill_switch_closes_everything_and_locks_entries():
    df = candles(uptrend_with_pullbacks())             # price ≈ 205, the position was bought at 300
    ex = Live(positions={"BTCUSDT": {**OPEN, "stoploss": {"price": "250"}}})
    bot, store = started_bot(df, ex, dry_run=False, max_daily_loss_pct=3)
    pushes = []
    bot.notify = lambda t, b: pushes.append(t)
    t = 1_800_000_000.0
    bot.guard(t)
    assert ("close", "BTCUSDT") in ex.calls
    st = store.load()
    assert st["locked"]["reason"].startswith("Daily loss limit") and any("KILL-SWITCH" in e["message"] for e in st["events"])
    assert "Crypto: kill-switch" in pushes

    # entries are refused while locked …
    sig_df = cut_at_last(candles(uptrend_with_pullbacks()), "long_entry")
    bot2, store2 = started_bot(sig_df, Live(leverage={"leverage": "2", "margin_type": "ISOLATED"}), dry_run=False)
    store2.update(lambda s: s.update(locked={"reason": "Daily loss limit reached", "at": "x", "day": "d"}))
    bot2.tick(now_after(sig_df))
    assert not [c for c in bot2._exchange.calls if c[0] == "order"]
    assert any("rejected" in e["message"] for e in store2.load()["events"])
    # … and the next UTC day lifts the lock
    bot.guard(t + 86_400)
    assert store.load()["day"]["date"] != st["day"]["date"] and not store.load().get("locked")


def test_entry_rejections_volume_and_cooldown():
    df = cut_at_last(candles(uptrend_with_pullbacks()), "long_entry")
    thin = df.copy()
    thin.loc[thin.index[-1], "volume"] = 0.01           # the signal candle traded almost nothing (the rest is 1.0)
    ex = Live(leverage={"leverage": "2", "margin_type": "ISOLATED"})
    bot, store = started_bot(thin, ex, dry_run=False)
    bot.tick(now_after(thin))
    assert not [c for c in ex.calls if c[0] == "order"]
    assert any("thin volume" in e["message"] for e in store.load()["events"])

    now = now_after(df)
    lost = [{"symbol": "BTCUSDT", "pnl": -1, "closed_at": iso(now - 3600 * k)} for k in (1, 2, 3)]
    ex2 = Live(leverage={"leverage": "2", "margin_type": "ISOLATED"}, closed=lost)
    bot2, store2 = started_bot(df, ex2, dry_run=False)
    bot2.tick(now)
    assert not [c for c in ex2.calls if c[0] == "order"]
    assert any("losing trades in a row" in e["message"] for e in store2.load()["events"])


def test_same_candle_gives_the_same_client_order_id_so_a_retry_cannot_double_up():
    df = cut_at_last(candles(uptrend_with_pullbacks()), "long_entry")
    ids = []
    for _ in range(2):                                  # e.g. a restart: a fresh bot, the same candle
        ex = Live(leverage={"leverage": "2", "margin_type": "ISOLATED"})
        bot, _ = started_bot(df, ex, dry_run=False)
        bot.tick(now_after(df))
        ids.append([c[2]["client_order_id"] for c in ex.calls if c[0] == "order"][0])
    assert ids[0] == ids[1] and ids[0].startswith("e921-BTCUSDT-") and ids[0].endswith("-L")
    ex = Live(positions={"BTCUSDT": dict(OPEN)}, leverage={"leverage": "2", "margin_type": "ISOLATED"})
    bot, _ = started_bot(df, ex, dry_run=False)
    bot.tick(now_after(df))
    assert not [c for c in ex.calls if c[0] == "order"], "an open position blocks a second order"


# ─────────────────────────────────────────────────────────────── tick / step size
@pytest.mark.parametrize("x,step,floor,ceil,text", [
    (142.57, 0.1, 142.5, 142.6, "142.6"),
    (0.0123456, 0.001, 0.012, 0.013, "0.013"),
    (5.0, 1, 5.0, 5.0, "5"),
    (0.27251, 0.0001, 0.2725, 0.2726, "0.2726"),
])
def test_step_rounding_never_breaks_the_exchange_precision(x, step, floor, ceil, text):
    assert _floor_step(x, step) == pytest.approx(floor)
    assert _ceil_step(x, step) == pytest.approx(ceil)
    assert _fmt(_ceil_step(x, step), step) == text
    assert _floor_step(x, 0) == x, "no step known: unchanged"
    steps = _floor_step(x, step) / step
    assert math.isclose(steps, round(steps), abs_tol=1e-6), "a whole number of steps"
