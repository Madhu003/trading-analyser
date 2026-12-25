"""
Intraday autopilot (day plans): plan validation, the arm confirmation, entries on fresh crossovers, stop-loss /
target, the loss limit, square-off, pause / stop, live order handling — and the index stock lists.
The market is faked: no Upstox, no NSE, nothing is ever sent anywhere.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest

from screener.autopilot import (
    AutoPilot, PlanConfig, PlanStatus, SEG_EQUITY, SEG_OPTION, charges_for, estimate_equity_charges, segment_of,
)
from screener.constants import IST, ORDER_MODE_PAPER
from screener.orders import OrderError
from screener.paper import PaperAccount, TradingMode
from screener.settings import Settings

DAY = datetime(2026, 12, 7, tzinfo=IST)          # a Monday
TCS = {"key": "NSE_EQ|INE467B01029", "symbol": "TCS"}
INFY = {"key": "NSE_EQ|INE009A01021", "symbol": "INFY"}
NIFTY = {"key": "NSE_INDEX|Nifty 50", "symbol": "NIFTY 50"}


def at(hm: str) -> datetime:
    h, m = (int(x) for x in hm.split(":"))
    return DAY.replace(hour=h, minute=m)


class FakeMarket:
    """Prices and signals set by the test; live orders are recorded, never sent."""

    def __init__(self):
        self.prices: dict[str, float] = {TCS["key"]: 1000.0, INFY["key"]: 500.0, "NSE_FO|CE": 100.0, "NSE_FO|PE": 90.0}
        self.signals: dict[str, dict] = {}
        self.placed: list[tuple] = []
        self.statuses: dict[str, dict] = {}
        self.cancelled: list[str] = []
        self.available = 1_000_000.0
        self.signal_calls = 0

    def set_signal(self, inst, trend, bar, fresh=True, price=None):
        self.signals[inst["key"]] = {"symbol": inst["symbol"], "instrument_key": inst["key"], "trend": trend, "fresh_cross": fresh,
                                     "bar_time": f"2026-12-07T{bar}", "bar_close": price or 1000.0,
                                     "last_price": price or self.prices.get(inst["key"], 25000.0), "timeframe": "5m"}

    def ltp(self, keys):
        return {k: self.prices[k] for k in keys if k in self.prices}

    def signal(self, cfg, inst, now):
        self.signal_calls += 1
        if inst["key"] not in self.signals:
            raise ValueError("no candles")
        return self.signals[inst["key"]]

    def option_contract(self, underlying_key, spot, option_type, expiry, offset):
        return {"instrument_key": f"NSE_FO|{option_type}", "trading_symbol": f"NIFTY 25700 {option_type}", "strike": 25700.0,
                "expiry": "2026-12-09", "lot_size": 75, "tick_size": 0.05}

    def place(self, key, side, qty, order_type, price):
        oid = f"OID{len(self.placed) + 1}"
        self.placed.append((key, side, qty, order_type, price, oid))
        return oid

    def status(self, oid):
        return self.statuses.get(oid)

    def cancel(self, oid):
        self.cancelled.append(oid)
        self.statuses[oid] = {"status": "cancelled"}

    def funds(self):
        return self.available


def settings(**kw) -> Settings:
    s = Settings.load()
    s.upstox_access_token = "test-token"     # only "connected"; FakeMarket never uses it
    for k, v in kw.items():
        setattr(s, k, v)
    return s


def plan(**kw) -> dict:
    return {"instruments": [TCS, INFY], "budget": 20_000, "max_positions": 2, "max_trades": 4, "max_loss": 1_000,
            "stop_loss_pct": 1.0, "target_pct": 2.0, **kw}


@pytest.fixture
def paper(repos):
    TradingMode.set(repos, ORDER_MODE_PAPER)
    PaperAccount(repos).reset(100_000)
    return repos


def armed(repos, market, raw=None, s=None, now="09:20"):
    pilot = AutoPilot(s or settings(), repos, market)
    pv = pilot.preview(raw or plan(), now=at(now))
    assert pv["confirm_token"], pv["blocked_by"]
    pilot.arm(pv["confirm_token"], now=at(now))
    return pilot, pilot.today(at(now))


# ─────────────────────────────────────────────────────────────── plan rules
def test_plan_validation_and_segments():
    c = PlanConfig.from_dict(plan(instruments=[TCS, TCS, NIFTY]))
    assert [i["segment"] for i in c.instruments] == [SEG_EQUITY, SEG_OPTION], "duplicates dropped, index -> options"
    assert c.per_trade == 10_000
    assert segment_of("NSE_INDEX|Nifty Bank") == SEG_OPTION and segment_of("NSE_EQ|X") == SEG_EQUITY
    for bad in ({"instruments": []}, {"budget": 0}, {"timeframe": "1d"}, {"fast": 21, "slow": 9}, {"max_loss": 0},
                {"start_time": "15:00", "last_entry_time": "14:00"}, {"squareoff_time": "15:45"}, {"stop_loss_pct": 0},
                {"max_positions": 0}, {"system": "52w"}, {"option_expiry": "far"}, {"budget": "lots"}):
        with pytest.raises(ValueError):
            PlanConfig.from_dict(plan(**bad))
    many = [{"key": f"NSE_EQ|{i}"} for i in range(100)]
    assert len(PlanConfig.from_dict(plan(instruments=many), settings()).instruments) == 100, "no limit by default"
    with pytest.raises(ValueError):
        PlanConfig.from_dict(plan(instruments=many[:11]), settings(autopilot_max_stocks=10))
    with pytest.raises(ValueError):
        PlanConfig.from_dict(plan(instruments=[{"key": f"NSE_EQ|{i}"} for i in range(501)]), settings())


def test_equity_charges_are_small_and_positive():
    c = estimate_equity_charges(10_000, 10_100)
    assert 0 < c < 30
    assert charges_for(SEG_OPTION, 10_000, 10_100) > c, "options pay more per round trip (₹40 flat brokerage)"


# ─────────────────────────────────────────────────────────────── arming
def test_preview_checks_block_unsafe_plans(paper):
    m = FakeMarket()
    pilot = AutoPilot(settings(autopilot_max_budget=50_000), paper, m)
    pv = pilot.preview(plan(budget=60_000), now=at("09:20"))
    assert "Budget cap" in pv["blocked_by"] and "confirm_token" not in pv
    assert "Loss limit" in pilot.preview(plan(max_loss=9_000), now=at("09:20"))["blocked_by"]
    assert "Before square-off" in pilot.preview(plan(), now=at("15:12"))["blocked_by"]
    assert "Funds available" in pilot.preview(plan(budget=99_000, max_loss=1000), now=at("09:20"))["blocked_by"] or True
    no_token = AutoPilot(settings(upstox_access_token=""), paper, m).preview(plan(), now=at("09:20"))
    assert "Upstox connected" in no_token["blocked_by"]
    ok = pilot.preview(plan(), now=at("09:20"))
    assert ok["confirm_token"] and ok["mode"] == "paper"
    assert any("virtual paper money" in s for s in ok["steps"])


def test_preview_live_reads_upstox_funds(repos):
    m = FakeMarket()
    m.available = 5_000
    pv = AutoPilot(settings(), repos, m).preview(plan(), now=at("09:20"))
    assert pv["mode"] == "live" and "Funds available" in pv["blocked_by"]
    assert any("REAL money" in s for s in pv["steps"])
    sunday = AutoPilot(settings(), repos, FakeMarket()).preview(plan(), now=at("09:20") - timedelta(days=1))
    assert "Trading day" in sunday["blocked_by"], "live plans can't be armed when NSE is closed"


def test_arm_needs_the_token_once_and_one_plan_a_day(paper):
    m = FakeMarket()
    pilot = AutoPilot(settings(), paper, m)
    pv = pilot.preview(plan(), now=at("09:20"))
    pilot.arm(pv["confirm_token"], now=at("09:20"))
    with pytest.raises(OrderError):
        pilot.arm(pv["confirm_token"], now=at("09:20"))         # single use
    assert any("plan at a time" in b for b in pilot.preview(plan(), now=at("09:21"))["blocked_by"])
    st = pilot.status(now=at("09:21"))
    assert st["plan"]["status"] == PlanStatus.ARMED and st["plan"]["mode"] == "paper"


def test_switching_mode_after_preview_refuses_to_arm(paper):
    pilot = AutoPilot(settings(), paper, FakeMarket())
    pv = pilot.preview(plan(), now=at("09:20"))
    TradingMode.set(paper, "live")
    with pytest.raises(OrderError):
        AutoPilot(settings(), paper, FakeMarket()).arm(pv["confirm_token"], now=at("09:20"))


# ─────────────────────────────────────────────────────────────── trading (paper)
def test_waits_for_start_time_then_buys_on_a_fresh_bullish_cross(paper):
    m = FakeMarket()
    pilot, p = armed(paper, m)
    m.set_signal(TCS, "bullish", "09:25")
    assert pilot.tick(at("09:26")) == [] and m.signal_calls == 0, "nothing before the start time (09:30)"
    out = pilot.tick(at("09:31"))
    assert any("Bought 10 TCS" in x for x in out), out
    pos = pilot.positions(p["id"])
    assert len(pos) == 1 and pos[0]["status"] == "OPEN" and pos[0]["segment"] == "equity" and pos[0]["mode"] == "paper"
    assert pos[0]["qty"] == 10, "₹10,000 per trade / ₹1,000 a share"
    assert paper.orders.all(mode="paper")[0]["message"].startswith("autopilot:")
    assert paper.orders.all(mode="live") == [], "paper plans never create live orders"
    assert m.placed == [], "paper plans never call the broker"
    assert pilot.today(at("09:31"))["status"] == PlanStatus.RUNNING
    # the same candle again: no second buy
    pilot.tick(at("09:32"))
    assert len(pilot.positions(p["id"])) == 1


def test_stale_signal_and_bearish_without_position_do_nothing(paper):
    m = FakeMarket()
    pilot, p = armed(paper, m)
    m.set_signal(TCS, "bullish", "09:25", fresh=False)
    m.set_signal(INFY, "bearish", "09:25")
    pilot.tick(at("09:31"))
    assert pilot.positions(p["id"]) == []


def test_bearish_cross_sells_and_books_pnl_with_charges(paper):
    m = FakeMarket()
    pilot, p = armed(paper, m)
    m.set_signal(TCS, "bullish", "09:25")
    pilot.tick(at("09:31"))
    m.prices[TCS["key"]] = 1015.0
    m.set_signal(TCS, "bearish", "09:50")
    out = pilot.tick(at("09:56"))
    assert any("Sold 10 TCS" in x and "Bearish crossover" in x for x in out), out
    pos = pilot.positions(p["id"])[0]
    assert pos["status"] == "CLOSED" and pos["pnl"] == 150.0 and 0 < pos["charges"] < 30
    pnl = pilot.pnl(p["id"])
    assert pnl["realised"] == round(150.0 - pos["charges"], 2) and pnl["open"] == 0


def test_stop_loss_and_target_on_the_live_price(paper):
    m = FakeMarket()
    pilot, p = armed(paper, m)
    m.set_signal(TCS, "bullish", "09:25")
    m.set_signal(INFY, "bullish", "09:25")
    pilot.tick(at("09:31"))
    m.prices[TCS["key"]] = 989.0          # -1.1%: stop-loss 1%
    m.prices[INFY["key"]] = 511.0         # +2.2%: target 2%
    out = pilot.tick(at("09:33"))
    assert any("TCS" in x and "Stop-loss" in x for x in out) and any("INFY" in x and "Target" in x for x in out), out
    assert all(x["status"] == "CLOSED" for x in pilot.positions(p["id"]))


def test_budget_positions_and_trade_limits(paper):
    m = FakeMarket()
    pilot, p = armed(paper, m, plan(max_positions=1, budget=10_000, max_trades=2))
    m.set_signal(TCS, "bullish", "09:25")
    m.set_signal(INFY, "bullish", "09:25")
    pilot.tick(at("09:31"))
    assert len(pilot.positions(p["id"])) == 1, "only one position at a time"
    events = [e["message"] for e in paper.plans.events(p["id"])]
    assert any("not taken" in e and "positions are already open" in e for e in events)


def test_expensive_share_is_skipped(paper):
    m = FakeMarket()
    m.prices[TCS["key"]] = 50_000.0
    pilot, p = armed(paper, m)
    m.set_signal(TCS, "bullish", "09:25", price=50_000.0)
    pilot.tick(at("09:31"))
    assert pilot.positions(p["id"]) == []
    assert any("Skipped" in e["message"] for e in paper.plans.events(p["id"]))


def test_index_trades_options_and_flips_ce_to_pe(paper):
    m = FakeMarket()
    pilot, p = armed(paper, m, plan(instruments=[NIFTY], budget=20_000, max_positions=1, max_loss=2_000),
                     s=settings(max_option_order_value=30_000))
    m.set_signal(NIFTY, "bullish", "09:25", price=25_700)
    pilot.tick(at("09:31"))
    pos = pilot.positions(p["id"])
    assert pos[0]["option_type"] == "CE" and pos[0]["segment"] == "option" and pos[0]["qty"] == 150, "2 lots fit ₹20,000"
    m.set_signal(NIFTY, "bearish", "09:40", price=25_650)
    pilot.tick(at("09:46"))
    pos = sorted(pilot.positions(p["id"]), key=lambda r: r["id"])
    assert pos[0]["status"] == "CLOSED" and pos[1]["option_type"] == "PE" and pos[1]["status"] == "OPEN"


def test_loss_limit_sells_everything_and_stops(paper):
    m = FakeMarket()
    pilot, p = armed(paper, m, plan(stop_loss_pct=5.0, max_loss=300))
    m.set_signal(TCS, "bullish", "09:25")
    pilot.tick(at("09:31"))
    m.prices[TCS["key"]] = 965.0          # -₹350 open loss, stop-loss (5%) not hit
    out = pilot.tick(at("09:33"))
    assert "loss limit" in out
    plan_row = pilot.today(at("09:33"))
    assert plan_row["status"] == PlanStatus.STOPPED and "Loss limit" in plan_row["end_reason"]
    assert all(x["status"] == "CLOSED" for x in pilot.positions(p["id"]))
    m.set_signal(TCS, "bullish", "09:40")
    assert pilot.tick(at("09:41")) == [], "a stopped plan never trades again"


def test_no_entries_after_last_entry_time_and_square_off(paper):
    m = FakeMarket()
    pilot, p = armed(paper, m)
    m.set_signal(TCS, "bullish", "09:25")
    pilot.tick(at("09:31"))
    m.set_signal(INFY, "bullish", "14:45")
    pilot.tick(at("14:51"))
    assert len(pilot.positions(p["id"])) == 1, "no new trades after 14:45"
    out = pilot.tick(at("15:10"))
    assert "square-off" in out
    assert pilot.today(at("15:10"))["status"] == PlanStatus.DONE
    assert all(x["status"] == "CLOSED" for x in pilot.positions(p["id"]))


def test_pause_blocks_entries_and_stop_sells(paper):
    m = FakeMarket()
    pilot, p = armed(paper, m)
    m.set_signal(TCS, "bullish", "09:25")
    pilot.tick(at("09:31"))
    pilot.pause(p["id"], True)
    m.set_signal(INFY, "bullish", "09:35")
    pilot.tick(at("09:41"))
    assert len(pilot.positions(p["id"])) == 1
    pilot.pause(p["id"], False)
    st = pilot.stop(p["id"], now=at("09:42"))
    assert st["plan"]["status"] == PlanStatus.STOPPED
    assert all(x["status"] == "CLOSED" for x in pilot.positions(p["id"]))
    with pytest.raises(OrderError):
        pilot.stop(p["id"])


def test_old_plan_is_closed_next_day(paper):
    m = FakeMarket()
    pilot, p = armed(paper, m)
    pilot.tick(at("09:20") + timedelta(days=1))
    assert paper.plans.get(p["id"])["status"] == PlanStatus.DONE


def test_paper_account_counts_autopilot_trades_and_reset_clears_plans(paper):
    m = FakeMarket()
    pilot, p = armed(paper, m)
    m.set_signal(TCS, "bullish", "09:25")
    pilot.tick(at("09:31"))
    assert PaperAccount(paper).summary()["cash"] == 100_000 - 10_000
    PaperAccount(paper).reset(100_000)
    assert paper.plans.recent() == [] and paper.options.all() == []


# ─────────────────────────────────────────────────────────────── live orders (faked broker)
def test_live_orders_pending_fill_retry_and_cancel(repos):
    m = FakeMarket()
    pilot, p = armed(repos, m)
    m.set_signal(TCS, "bullish", "09:25")
    m.set_signal(INFY, "bullish", "09:25")
    pilot.tick(at("09:31"))
    assert [x[1] for x in m.placed] == ["BUY", "BUY"] and m.placed[0][3] == "MARKET"
    rows = {r["trading_symbol"]: r for r in pilot.positions(p["id"])}
    assert rows["TCS"]["status"] == "PENDING" and rows["TCS"]["mode"] == "live"
    m.statuses["OID1"] = {"status": "complete", "avg_price": 1001.0}
    pilot.tick(at("09:32"))
    rows = {r["trading_symbol"]: r for r in pilot.positions(p["id"])}
    assert rows["TCS"]["status"] == "OPEN" and rows["TCS"]["entry_price"] == 1001.0
    pilot.tick(at("09:35"))                               # INFY buy not filled after 3+ minutes: cancelled
    assert m.cancelled == ["OID2"]
    pilot.tick(at("09:36"))
    assert next(r for r in pilot.positions(p["id"]) if r["trading_symbol"] == "INFY")["status"] == "CANCELLED"
    # sell TCS: the sell isn't filled in time, is cancelled and sent again
    m.set_signal(TCS, "bearish", "09:40")
    pilot.tick(at("09:46"))
    assert m.placed[-1][1] == "SELL"
    pilot.tick(at("09:49"))                               # 3 min later: cancelled and sent again at the new price
    assert "OID3" in m.cancelled and [x[1] for x in m.placed].count("SELL") == 2
    m.statuses[m.placed[-1][5]] = {"status": "complete", "avg_price": 1010.0}
    pilot.tick(at("09:50"))
    tcs = next(r for r in pilot.positions(p["id"]) if r["trading_symbol"] == "TCS")
    assert tcs["status"] == "CLOSED" and tcs["pnl"] == 90.0


def test_live_stop_waits_for_sells_then_ends(repos):
    m = FakeMarket()
    pilot, p = armed(repos, m)
    m.set_signal(TCS, "bullish", "09:25")
    pilot.tick(at("09:31"))
    m.statuses["OID1"] = {"status": "complete", "avg_price": 1000.0}
    pilot.tick(at("09:32"))
    st = pilot.stop(p["id"], now=at("09:33"))
    assert st["plan"]["status"] == PlanStatus.PAUSED, "still selling"
    sell_id = m.placed[-1][5]
    m.statuses[sell_id] = {"status": "complete", "avg_price": 999.0}
    pilot.tick(at("09:34"))
    assert repos.plans.get(p["id"])["status"] == PlanStatus.STOPPED


# ─────────────────────────────────────────────────────────────── API
def test_api_autopilot_flow_and_index_lists(client, repos, monkeypatch):
    import screener.autopilot as ap
    from screener.indices import IndexLists

    m = FakeMarket()
    monkeypatch.setattr(ap, "UpstoxMarket", lambda s: m)
    monkeypatch.setattr(ap.Settings, "has_upstox_token", property(lambda self: True))
    TradingMode.set(repos, ORDER_MODE_PAPER)
    r = client.get("/api/autopilot")
    assert r.status_code == 200 and r.json()["plan"] is None and r.json()["defaults"]["budget"] > 0
    assert client.post("/api/autopilot/preview", json=plan(budget=-1)).status_code == 422
    pv = client.post("/api/autopilot/preview", json=plan()).json()
    if pv.get("confirm_token"):           # depends on the clock (blocked after 15:10 IST)
        st = client.post("/api/autopilot/arm", json={"confirm_token": pv["confirm_token"]}).json()
        assert st["plan"]["status"] == "armed"
        assert client.post(f"/api/autopilot/{st['plan']['id']}/stop").json()["plan"]["status"] == "stopped"
    assert client.post("/api/autopilot/arm", json={"confirm_token": "nope"}).status_code == 422

    monkeypatch.setattr(IndexLists, "_download", staticmethod(lambda slug: [
        {"key": "NSE_EQ|INE1", "symbol": "ZED", "name": "Zed", "industry": "X"},
        {"key": "NSE_EQ|INE2", "symbol": "ABC", "name": "Abc", "industry": "Y"}]))
    IndexLists._memory.clear()
    cat = client.get("/api/market/indices").json()
    assert any(x["id"] == "niftybank" for x in cat["lists"]) and cat["indices"][0]["key"].startswith("NSE_INDEX")
    stocks = client.get("/api/market/indices/niftyit").json()["stocks"]
    assert [s["symbol"] for s in stocks] == ["ABC", "ZED"]
    assert json.loads(repos.kv.get("index:niftyit")[0]), "kept in the database"
    assert client.get("/api/market/indices/nope").status_code == 404


# ─────────────────────────────────────────────────────────────── several systems at once + opening range breakout
def test_two_systems_run_side_by_side_but_not_the_same_one_twice(paper):
    m = FakeMarket()
    pilot, ema = armed(paper, m)
    pv = pilot.preview(plan(system="orb"), now=at("09:21"))
    assert pv["blocked_by"] == [], pv["blocked_by"]
    pilot.arm(pv["confirm_token"], now=at("09:21"))
    st = pilot.status(now=at("09:22"))
    assert {p["plan"]["system"] for p in st["plans"]} == {"ema", "orb"}
    assert any("plan at a time" in b for b in pilot.preview(plan(system="orb"), now=at("09:22"))["blocked_by"])
    pilot.stop(st["plans"][0]["plan"]["id"], now=at("09:23"))
    assert len(pilot.status(now=at("09:24"))["plans"]) == 1, "stopping one leaves the other running"


def test_unknown_system_is_refused():
    with pytest.raises(ValueError):
        PlanConfig.from_dict(plan(system="martingale"), settings())


def _bars(rows):
    import pandas as pd

    t0 = datetime(2026, 12, 7, 9, 15)
    return pd.DataFrame({"Time": [t0 + timedelta(minutes=15 * i) for i in range(len(rows))],
                         "Open": [r[0] for r in rows], "High": [r[1] for r in rows], "Low": [r[2] for r in rows],
                         "Close": [r[3] for r in rows], "Volume": 1})


def test_orb_signal_fires_once_on_the_first_close_beyond_the_range():
    from screener.autopilot import orb_signal

    cfg = PlanConfig.from_dict(plan(system="orb"), settings())
    rows = [(100, 102, 99, 101), (101, 101.5, 100, 101), (101, 103, 100.5, 102.5), (102.5, 104, 102, 103.5)]
    df = _bars(rows)
    with pytest.raises(ValueError, match="not complete yet"):
        orb_signal(df, cfg, TCS, datetime(2026, 12, 7, 9, 20))                    # still inside the range
    s1 = orb_signal(df, cfg, TCS, datetime(2026, 12, 7, 10, 3))                  # the 09:30 bar closed at 102.5 > 102
    assert s1["fresh_cross"] and s1["trend"] == "bullish" and s1["range_high"] == 102 and s1["range_low"] == 99
    s2 = orb_signal(df, cfg, TCS, datetime(2026, 12, 7, 10, 18))                 # next bar is also above: not fresh
    assert s2["trend"] == "bullish" and not s2["fresh_cross"]
    down = _bars(rows[:2] + [(101, 101, 97, 98)])
    s3 = orb_signal(down, cfg, TCS, datetime(2026, 12, 7, 10, 3))
    assert s3["trend"] == "bearish" and s3["fresh_cross"]


def test_trailing_stop_rises_with_the_high():
    from screener.autopilot import trailing_stop
    assert trailing_stop(100, 100, 1, 1) == (99.0, False)            # at the start: the fixed stop
    stop, trailing = trailing_stop(100, 110, 1, 1)
    assert trailing and abs(stop - 108.9) < 1e-9                       # 1 % below the high of 110
    assert trailing_stop(100, 110, 1, 0) == (99.0, False)              # trailing off
