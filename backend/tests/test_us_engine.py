"""US engine + service + handlers: decisions once a day, holiday / bad-data skips, duplicate protection, guard, paper default,
confirm tokens, ORB flatten, stop. No network: a fake data module and a fake Upstox broker are injected."""
from __future__ import annotations

import types
from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from app.services.reports import ReportsService
from app.services.us import UsService, _account_cache, _backtest_cache
from screener.paper import TradingMode
from tests.test_us_strategies import daily as synth_daily
from tests.test_us_strategies import from_closes, ramp
from us import engine as E
from us import strategies as S
from us.broker import UsApiError
from us.data import DataError
from us.engine import ET, UsEngine, UsStateStore, guard
from us.paper import UsPaperAccount
from us.universe import DEFAULT_STOCKS

THU = datetime(2026, 12, 17, 17, 0, tzinfo=ET)       # a Thursday, 17:00 ET: the day's bar is final
FRI = datetime(2026, 12, 18, 9, 40, tzinfo=ET)
XMAS = datetime(2026, 12, 25, 17, 0, tzinfo=ET)


@pytest.fixture(autouse=True)
def clean():
    E._HOL.clear(), _account_cache.clear(), _backtest_cache.clear()
    yield


class FakeData:
    def __init__(self):
        self.daily, self.intra, self.quotes, self.fail = {}, {}, {}, set()

    def fetch_daily(self, s, years=2):
        if s in self.fail or s not in self.daily:
            raise DataError(f"{s}: no data")
        return self.daily[s].copy()

    def fetch_intraday(self, s, interval="5m", days=5, max_age=None):
        if s in self.fail or s not in self.intra:
            raise DataError(f"{s}: stale")
        return self.intra[s].copy()

    def quote(self, s):
        if s not in self.quotes:
            raise DataError(f"{s}: no quote")
        return self.quotes[s]

    def data_health(self):
        return {"ok": True, "last_error": None, "last_ok": "2026-12-17T16:00:00"}


def universe_data(candidates=("AAPL", "MSFT"), end="2026-12-17") -> FakeData:
    d = FakeData()
    flat = from_closes([100.0] * 300, end=end)
    good = ramp(300, end=end, last_volume=6e6)
    for s in DEFAULT_STOCKS + ["SPY", "QQQ", "TLT", "GLD", "SGOV", "SHV"]:
        d.daily[s] = good if s in candidates or s == "SPY" else flat
    return d


class FakeBroker:
    def __init__(self):
        self.book, self.placed, self.cancelled, self.hold, self.hol = [], [], [], [], []
        self._funds, self.fail_place = {"available_margin": 10_000.0}, None
        self.instruments = types.SimpleNamespace(fractionable=lambda s: False)

    def holidays(self, date=None):
        return self.hol

    def funds(self):
        if isinstance(self._funds, Exception):
            raise self._funds
        return self._funds

    def holdings(self):
        return self.hold

    def order_book(self, tag=None):
        return [o for o in self.book if tag is None or o.get("tag") == tag]

    def place(self, symbol, side, order_type, quantity=None, amount=None, price=None, tag=None, *, ref_price=None, holdings=None):
        if self.fail_place:
            raise self.fail_place
        oid = f"OID{len(self.placed) + 1}"
        self.placed.append({"symbol": symbol, "side": side, "quantity": quantity, "price": price, "tag": tag})
        self.book.append({"order_id": oid, "trading_symbol": symbol, "transaction_type": side, "status": "open", "tag": tag})
        return oid

    def cancel(self, oid):
        self.cancelled.append(oid)
        for o in self.book:
            if o["order_id"] == oid:
                o["status"] = "cancelled"
        return oid


def boot(repos, sid="us_52w", mode="paper", cap=5000.0, cfg=None, **extra):
    cfg = {"min_order_usd": 100, **(cfg or {})} if sid in ("us_52w", "us_dual", "us_rsi2") else (cfg or {})
    UsStateStore(repos, sid).update(lambda s: s.update(running=True, mode=mode, config=S.make_config(sid, cfg).public(),
                                                       capital_usd=cap, **extra))


def engine(repos, data, broker=None, when=THU):
    clock = [when]
    eng = UsEngine(repos, None, lambda: broker, data, clock=lambda: clock[0])
    eng.clock_box = clock
    return eng


def st_of(repos, sid="us_52w"):
    return UsStateStore(repos, sid).load()


def texts(st):
    return " | ".join(e["message"] for e in st["events"])


# ───────────────────────────────────────────────────────────── daily decisions
def test_daily_decides_once_then_fills_at_next_open_paper(repos):
    data, eng = universe_data(), None
    eng = engine(repos, data)
    boot(repos)
    eng.tick("us_52w")
    st = st_of(repos)
    assert st["last_decision_day"] == "2026-12-17"
    assert sorted(p["symbol"] for p in st["pending"]) == ["AAPL", "MSFT"] and all(p["status"] == "queued" for p in st["pending"])
    assert not UsPaperAccount(repos).state()["holdings"]                       # nothing fills before the next session
    n_events = len(st["events"])
    eng.tick("us_52w")
    eng.tick("us_52w")
    assert len(st_of(repos)["pending"]) == 2 and len(st_of(repos)["events"]) == n_events          # decided ONCE
    eng.clock_box[0] = FRI.replace(hour=9, minute=31)
    data.quotes = {"AAPL": 160.0, "MSFT": 161.0}
    eng.tick("us_52w")
    assert not UsPaperAccount(repos).state()["holdings"]                       # before 09:35 ET: wait
    eng.clock_box[0] = FRI
    eng.tick("us_52w")
    st = st_of(repos)
    assert sorted(st["positions"]) == ["AAPL", "MSFT"] and st["pending"] == []
    assert set(UsPaperAccount(repos).state()["holdings"]) == {"AAPL", "MSFT"}
    assert all(o["mode"] == "paper" and o["status"] == "filled" for o in st["orders"])


def test_holiday_and_weekend_skip(repos):
    data, broker = universe_data(), FakeBroker()
    broker.hol = [{"date": "2026-12-25", "description": "Christmas"}]
    eng = engine(repos, data, broker, XMAS)
    boot(repos)
    eng.tick("us_52w")
    st = st_of(repos)
    assert st["last_decision_day"] is None and st["pending"] == [] and "market closed" in texts(st)
    eng.clock_box[0] = datetime(2026, 12, 19, 17, 0, tzinfo=ET)          # Saturday
    eng.tick("us_52w")
    assert st_of(repos)["pending"] == []


def test_holiday_list_unavailable_means_closed(repos):
    broker = FakeBroker()
    broker.holidays = lambda date=None: (_ for _ in ()).throw(UsApiError("NETWORK", "down"))
    eng = engine(repos, universe_data(), broker)
    boot(repos, mode="live")
    TradingMode.set(repos, "live")
    eng.tick("us_52w")
    assert broker.placed == [] and st_of(repos)["last_decision_day"] is None


def test_data_unreliable_aborts(repos):
    data = universe_data()
    data.fail = set(DEFAULT_STOCKS[:20])                                      # 20 of 61 symbols fail: > 20%
    eng = engine(repos, data)
    boot(repos)
    eng.tick("us_52w")
    st = st_of(repos)
    assert st["pending"] == [] and st["last_decision_day"] is None and "data unreliable, no orders" in texts(st)
    data.fail = {"SPY"}                                                       # SPY missing alone aborts as well
    st_before = len(st["events"])
    UsStateStore(repos, "us_52w").update(lambda s: s.update(data_retry=0))
    eng.tick("us_52w")
    assert "SPY missing" in texts(st_of(repos)) and len(st_of(repos)["events"]) > st_before
    data.fail = set()                                                         # stale SPY (yesterday's bar) aborts too
    data.daily["SPY"] = ramp(300, end="2026-12-16")
    UsStateStore(repos, "us_52w").update(lambda s: s.update(data_retry=0))
    eng.tick("us_52w")
    assert "stale" in texts(st_of(repos)) and st_of(repos)["pending"] == []


# ───────────────────────────────────────────────────────────── live: duplicates, guard, mode
def test_live_places_limit_orders_with_tag_and_does_not_duplicate(repos):
    TradingMode.set(repos, "live")
    data, broker = universe_data(), FakeBroker()
    broker.book = [{"order_id": "PRE", "trading_symbol": "AAPL", "transaction_type": "BUY", "status": "open", "tag": "trdr-us_52w-20261217"}]
    eng = engine(repos, data, broker)
    boot(repos, mode="live")
    eng.tick("us_52w")
    assert [p["symbol"] for p in broker.placed] == ["MSFT"]                  # AAPL already in the order book under the tag
    p = broker.placed[0]
    assert p["tag"] == "trdr-us_52w-20261217" and p["side"] == "BUY" and p["quantity"] == 4 and p["price"] > 159.8
    assert "already exists" in texts(st_of(repos))
    # nothing is re-placed later the same day
    UsStateStore(repos, "us_52w").update(lambda s: s.update(last_decision_day=None))
    eng.tick("us_52w")
    assert [p["symbol"] for p in broker.placed] == ["MSFT"]


def test_live_maybe_placed_is_never_retried(repos):
    TradingMode.set(repos, "live")
    broker = FakeBroker()
    broker.fail_place = UsApiError("NETWORK", "timeout", maybe_placed=True)
    eng = engine(repos, universe_data(("AAPL",)), broker)
    boot(repos, mode="live")
    eng.tick("us_52w")
    st = st_of(repos)
    assert [p["status"] for p in st["pending"]] == ["unknown"] and "UNKNOWN" in texts(st)
    broker.fail_place = None
    UsStateStore(repos, "us_52w").update(lambda s: s.update(last_decision_day=None))
    eng.tick("us_52w")
    assert broker.placed == []                                                # blocked: check the Upstox order book first


def test_live_state_in_paper_app_mode_places_nothing(repos):
    TradingMode.set(repos, "paper")
    broker = FakeBroker()
    eng = engine(repos, universe_data(), broker)
    boot(repos, mode="live")
    eng.tick("us_52w")
    assert broker.placed == [] and "PAPER mode" in texts(st_of(repos))


def test_live_refused_when_funds_too_low(repos):
    TradingMode.set(repos, "live")
    broker = FakeBroker()
    broker._funds = {"available_margin": 50.0}
    eng = engine(repos, universe_data(), broker)
    boot(repos, mode="live")
    eng.tick("us_52w")
    assert broker.placed == [] and "not enough funds" in texts(st_of(repos))


def test_live_reconcile_fill_and_holdings(repos):
    TradingMode.set(repos, "live")
    broker = FakeBroker()
    eng = engine(repos, universe_data(("AAPL",)), broker)
    boot(repos, mode="live")
    eng.tick("us_52w")
    oid = broker.placed[0] and broker.book[0]["order_id"]
    broker.book[0].update(status="complete", filled_quantity=4, average_price=160.1)
    broker.hold = [{"trading_symbol": "AAPL", "quantity": 4}]
    eng.clock_box[0] = FRI
    eng.tick("us_52w")
    st = st_of(repos)
    assert st["positions"]["AAPL"]["qty"] == 4 and st["positions"]["AAPL"]["entry"] == 160.1 and st["pending"] == []
    assert any(o["status"] == "filled" and o["mode"] == "live" for o in st["orders"]) and oid


# ───────────────────────────────────────────────────────────── guard
def gst(**kw):
    st = E.blank()
    st.update(running=True, mode="live", capital_usd=1000.0, **kw)
    return st


def test_guard_rules():
    day = "2026-12-17"
    assert guard(gst(), "BUY", "AAPL", 500, funds=2000, live=True, day=day) is None
    assert "stopped" in guard({**gst(), "running": False}, "BUY", "AAPL", 500, day=day)
    assert "outside" in guard(gst(), "BUY", "AAPL", 0.5, day=day) and "outside" in guard(gst(), "BUY", "AAPL", 50_000, day=day)
    assert "capital cap" in guard(gst(), "BUY", "AAPL", 1200, funds=5000, live=True, day=day)
    st = gst(positions={"MSFT": {"qty": 2, "entry": 400.0}})                       # 800 at work
    assert "capital cap" in guard(st, "BUY", "AAPL", 300, funds=5000, live=True, day=day)
    assert guard(st, "BUY", "AAPL", 200, funds=5000, live=True, day=day) is None
    assert "no shorting" in guard(gst(), "SELL", "AAPL", 100, 1, day=day)           # nothing held
    assert "no shorting" in guard(st, "SELL", "MSFT", 400, 5, day=day)              # more than held
    assert guard(st, "SELL", "MSFT", 400, 1, day=day) is None
    assert "funds" in guard(gst(), "BUY", "AAPL", 500, funds=100, live=True, day=day)
    assert "funds unknown" in guard(gst(), "BUY", "AAPL", 500, funds=None, live=True, day=day)
    assert "state is not live" in guard({**gst(), "mode": "paper"}, "BUY", "AAPL", 500, funds=900, live=True, day=day)
    lost = gst(pnl={"realized": -25.0, "day": day, "day_realized": -25.0})          # 2% of 1000 = 20
    assert "daily loss" in guard(lost, "BUY", "AAPL", 100, funds=900, live=True, day=day) and lost["halted_day"] == day
    assert guard(lost, "SELL", "AAPL", 100, 1, day=day) is not None                 # nothing held, but not blocked by the loss cap
    full = gst(orders_today={"day": day, "n": 20})
    assert "max orders" in guard(full, "BUY", "AAPL", 100, funds=900, live=True, day=day)


# ───────────────────────────────────────────────────────────── ORB
def orb_frames():
    prev = pd.date_range("2026-12-16 09:30", periods=78, freq="5min")
    cur = pd.date_range("2026-12-17 09:30", periods=6, freq="5min")
    p = pd.DataFrame({"Time": prev, "Open": 95.0, "High": 95.5, "Low": 94.5, "Close": 95.0, "Volume": 1e5})
    rng = pd.DataFrame({"Time": cur, "Open": 99.0, "High": 100.0, "Low": 98.0, "Close": 99.5, "Volume": 1e5})
    brk = pd.DataFrame({"Time": [pd.Timestamp("2026-12-17 10:00")], "Open": 100.0, "High": 101.5, "Low": 99.9, "Close": 101.0, "Volume": 3e5})
    return pd.concat([p, rng, brk], ignore_index=True)


def test_orb_enters_once_and_flattens(repos):
    data = FakeData()
    data.intra = {"AAPL": orb_frames()}
    data.quotes = {"AAPL": 101.0}
    eng = engine(repos, data, None, datetime(2026, 12, 17, 10, 6, tzinfo=ET))
    boot(repos, "us_orb", cfg={"symbols": ["AAPL"]})
    eng.tick("us_orb")
    st = st_of(repos, "us_orb")
    assert "AAPL" in st["positions"] and st["positions"]["AAPL"]["stop"] < 101 and st["traded"]["symbols"] == ["AAPL"]
    q = st["positions"]["AAPL"]["qty"]
    eng.tick("us_orb")
    assert st_of(repos, "us_orb")["positions"]["AAPL"]["qty"] == q            # no second buy
    data.quotes["AAPL"] = 102.0
    eng.clock_box[0] = datetime(2026, 12, 17, 15, 50, tzinfo=ET)
    eng.tick("us_orb")
    st = st_of(repos, "us_orb")
    assert st["positions"] == {} and st["closed"][0]["symbol"] == "AAPL" and st["closed"][0]["mode"] == "paper"
    eng.clock_box[0] = datetime(2026, 12, 17, 11, 0, tzinfo=ET)             # same signal again: one trade per symbol per day
    eng.tick("us_orb")
    assert st_of(repos, "us_orb")["positions"] == {}
    rows = ReportsService(repos).reports(mode="paper")["rows"]
    assert any(r["asset"] == "us_equity" and r["system"] == "us_orb" and r["status"] == "closed" for r in rows)


def test_orb_stale_data_no_trade(repos):
    data = FakeData()
    data.quotes = {"AAPL": 101.0}
    eng = engine(repos, data, None, datetime(2026, 12, 17, 10, 6, tzinfo=ET))
    boot(repos, "us_orb", cfg={"symbols": ["AAPL"]})
    eng.tick("us_orb")
    st = st_of(repos, "us_orb")
    assert st["positions"] == {} and "data unreliable" in texts(st)


# ───────────────────────────────────────────────────────────── stop
def test_stop_cancels_open_orders_and_can_close_positions(repos):
    TradingMode.set(repos, "live")
    broker = FakeBroker()
    eng = engine(repos, universe_data(("AAPL", "MSFT")), broker)
    boot(repos, mode="live")
    eng.tick("us_52w")
    assert len(broker.placed) == 2
    st = eng.stop("us_52w")
    assert st["running"] is False and sorted(broker.cancelled) == ["OID1", "OID2"] and st["pending"] == []
    # paper: close_all sells at the quote
    boot(repos, "us_rsi2", cfg={"symbols": ["SPY"]})
    UsPaperAccount(repos).buy("SPY", usd=1000, price=500.0)
    UsStateStore(repos, "us_rsi2").update(lambda s: s["positions"].update(SPY={"qty": 2.0, "entry": 500.0, "opened_at": "2026-12-16", "mode": "paper"}))
    eng.data.quotes["SPY"] = 510.0
    out = eng.stop("us_rsi2", close_all=True)
    assert out["positions"] == {} and out["closed"][0]["symbol"] == "SPY" and not UsPaperAccount(repos).state()["holdings"]


# ───────────────────────────────────────────────────────────── service + handlers
@pytest.fixture
def fakes(monkeypatch):
    from app.services import us as svc
    from us import data as real

    data, broker = universe_data(), FakeBroker()
    for n in ("fetch_daily", "fetch_intraday", "quote", "data_health"):
        monkeypatch.setattr(real, n, getattr(data, n))
    monkeypatch.setattr(svc, "make_broker", lambda settings: broker)
    data.broker = broker
    return data


def preview(client, sid="us_rsi2", **body):
    return client.post(f"/api/us/{sid}/preview", json=body)


def test_status_shape(client, fakes):
    d = client.get("/api/us").json()
    assert set(d) == {"app_mode", "connection", "market", "systems", "paper", "live"}
    assert set(d["connection"]) == {"upstox", "us_activated", "data"} and d["connection"]["us_activated"] is True
    assert set(d["connection"]["data"]) == {"ok", "last_error", "last_ok"} and set(d["market"]) == {"open", "holiday", "checked_at"}
    assert [s["id"] for s in d["systems"]] == ["us_52w", "us_dual", "us_orb", "us_rsi2"]
    s = d["systems"][0]
    assert {"label", "about", "kind", "defaults", "config", "running", "mode", "started_at", "last_run", "next_run", "summary"} <= set(s)
    assert set(s["summary"]) >= {"positions", "value_usd", "pnl_usd"} and s["running"] is False and s["mode"] is None
    assert d["paper"]["cash"] == 10000 and d["paper"]["holdings"] == [] and d["live"]["funds"] == {"available_margin": 10000.0}


def test_status_not_activated(client, fakes):
    fakes.broker._funds = UsApiError("UDAPI1316", "not activated")
    d = client.get("/api/us").json()
    assert d["connection"]["us_activated"] is False and d["live"]["funds"] is None


def test_start_needs_a_confirmed_token_and_defaults_to_paper(client, fakes, repos):
    assert client.post("/api/us/us_rsi2/start", json={}).status_code == 422
    assert client.post("/api/us/us_rsi2/start", json={"confirm_token": "nope"}).status_code == 422
    pv = preview(client, config={"symbols": ["SPY"]}).json()
    assert pv["mode"] == "paper" and pv["blocked_by"] == [] and pv["confirm_token"]
    names = [c["check"] for c in pv["checks"]]
    for n in ("Upstox connected", "US account activated", "Price data (Yahoo)", "Market", "Order size vs the $1 minimum fee", "Backtest"):
        assert n in names
    assert client.post("/api/us/us_52w/start", json={"confirm_token": pv["confirm_token"]}).status_code == 422     # wrong system
    pv = preview(client, config={"symbols": ["SPY"]}).json()
    r = client.post("/api/us/us_rsi2/start", json={"confirm_token": pv["confirm_token"]})
    assert r.status_code == 200 and r.json()["system"]["running"] and r.json()["system"]["mode"] == "paper"
    assert client.post("/api/us/us_rsi2/start", json={"confirm_token": pv["confirm_token"]}).status_code == 422    # one-time
    assert preview(client).json()["blocked_by"] == ["Not already running"]
    r = client.post("/api/us/us_rsi2/stop", json={})
    assert r.status_code == 200 and r.json()["system"]["running"] is False
    assert [e["level"] for e in r.json()["events"]][:2] == ["warn", "warn"]


def test_live_needs_live_mode_flag_capital_and_broker(client, fakes, repos):
    TradingMode.set(repos, "paper")
    pv = preview(client, live=True, capital_usd=1000).json()
    assert pv["mode"] == "live" and "App is in LIVE mode" in pv["blocked_by"] and "confirm_token" not in pv
    TradingMode.set(repos, "live")
    assert "confirm_token" in preview(client, live=True, capital_usd=1000).json()
    pv = preview(client, live=True, capital_usd=6000).json()
    assert "Capital cap" in pv["blocked_by"] and "confirm_token" not in pv
    assert preview(client, live=True, capital_usd=20000).json()["blocked_by"]                 # far over the funds too
    fakes.broker._funds = UsApiError("UDAPI1316", "not activated")
    _account_cache.clear()
    assert "US account activated" in preview(client, live=True, capital_usd=1000).json()["blocked_by"]
    fakes.broker._funds = {"available_margin": 10_000.0}
    _account_cache.clear()
    pv = preview(client, config={}, capital_usd=1000).json()                                    # no `live` flag: paper, even in LIVE app mode
    assert pv["mode"] == "paper"
    assert preview(client, live="yes", capital_usd=1000).json()["mode"] == "paper"              # only a real true counts
    assert preview(client, capital_usd="abc").status_code == 422 and preview(client, config={"nope": 1}).status_code == 422


def test_live_start_rechecks_mode_at_click(client, fakes, repos):
    TradingMode.set(repos, "live")
    pv = preview(client, live=True, capital_usd=1000).json()
    TradingMode.set(repos, "paper")
    assert client.post("/api/us/us_rsi2/start", json={"confirm_token": pv["confirm_token"]}).status_code == 422
    TradingMode.set(repos, "live")
    pv = preview(client, live=True, capital_usd=1000).json()
    r = client.post("/api/us/us_rsi2/start", json={"confirm_token": pv["confirm_token"]})
    assert r.status_code == 200 and r.json()["system"]["mode"] == "live" and st_of(repos, "us_rsi2")["capital_usd"] == 1000


def test_concurrent_live_systems_must_fit_the_funds(client, fakes, repos):
    TradingMode.set(repos, "live")
    fakes.broker._funds = {"available_margin": 1500.0}
    pv = preview(client, "us_rsi2", live=True, capital_usd=1000).json()
    assert client.post("/api/us/us_rsi2/start", json={"confirm_token": pv["confirm_token"]}).status_code == 200
    pv = preview(client, "us_dual", live=True, capital_usd=1000).json()                        # 1000 + 1000 > 1500
    assert "All live systems' caps fit the funds" in pv["blocked_by"] and "confirm_token" not in pv
    assert "confirm_token" in preview(client, "us_dual", live=True, capital_usd=500).json()
    # the token is checked again at the click: funds dropped meanwhile
    pv = preview(client, "us_dual", live=True, capital_usd=500).json()
    fakes.broker._funds = {"available_margin": 1200.0}
    _account_cache.clear()
    assert client.post("/api/us/us_dual/start", json={"confirm_token": pv["confirm_token"]}).status_code == 422


def test_detail_scan_and_errors(client, fakes):
    assert client.get("/api/us/nope").status_code == 404 and client.post("/api/us/nope/scan").status_code == 404
    d = client.get("/api/us/us_52w").json()
    assert set(d) >= {"system", "events", "positions", "orders", "watch", "last_decision"} and d["last_decision"] is None
    r = client.post("/api/us/us_52w/scan")
    assert r.status_code == 200 and set(r.json()) >= {"as_of", "buys", "sells", "watch"} and r.json()["as_of"] == "2026-12-17"
    fakes.fail = {"SPY"}
    assert client.post("/api/us/us_52w/scan").status_code == 502
    assert client.get("/api/us").status_code == 200


def test_backtest_endpoint(client, fakes):
    fakes.daily["SPY"] = synth_daily(700, seed=1, end="2026-12-17")
    fakes.daily["QQQ"] = synth_daily(700, seed=2, end="2026-12-17")
    r = client.post("/api/us/backtest", json={"system": "us_rsi2", "config": {"symbols": ["SPY", "QQQ"]}, "years": 2, "start_cash": 5000})
    assert r.status_code == 200
    d = r.json()
    assert d["system"] == "us_rsi2" and set(d) >= {"from", "to", "symbols", "trades", "equity", "metrics", "cfg"}
    assert 0 < len(d["equity"]) <= 400 and set(d["equity"][0]) == {"t", "v"} and d["symbols"] == ["QQQ", "SPY"]
    assert client.post("/api/us/backtest", json={}).status_code == 404
    assert client.post("/api/us/backtest", json={"system": "us_rsi2", "years": 99}).status_code == 422
    assert client.post("/api/us/backtest", json={"system": "us_rsi2", "symbols": ["bad sym!"]}).status_code == 422
    assert client.post("/api/us/backtest", json={"system": "us_rsi2", "config": {"zzz": 1}}).status_code == 422
    assert client.post("/api/us/backtest", json={"system": "us_rsi2", "start_cash": -1}).status_code == 422
    fakes.fail = {"SPY", "QQQ"}
    _backtest_cache.clear()
    r = client.post("/api/us/backtest", json={"system": "us_rsi2", "config": {"symbols": ["SPY", "QQQ"]}})
    assert r.status_code == 502 and "unavailable" in r.json()["detail"]


def test_reports_include_open_us_positions(repos):
    UsStateStore(repos, "us_rsi2").update(lambda s: s["positions"].update(SPY={"qty": 2.0, "entry": 500.0, "opened_at": "2026-12-16T15:00:00+00:00",
                                                                                "mode": "paper", "reason": "x"}))
    rows = ReportsService(repos).reports(mode="paper")["rows"]
    r = next(r for r in rows if r["asset"] == "us_equity")
    assert r["system_name"].startswith("US:") and r["status"] == "open" and r["invested"] == 1000
    assert ReportsService(repos).reports(mode="live")["rows"] == []


def test_preview_accepts_exactly_what_the_dashboard_form_sends(client):
    """Regression: the form sends capital_usd inside config ("unknown setting(s): ['capital_usd']")."""
    systems = client.get("/api/us").json()["systems"]
    assert len(systems) == 4
    for s in systems:
        body = {"config": {**s["defaults"], **s["config"], "capital_usd": 1500}, "live": False, "capital_usd": 1500}
        r = client.post(f"/api/us/{s['id']}/preview", json=body)
        assert r.status_code == 200, (s["id"], r.text)
        r2 = client.post(f"/api/us/{s['id']}/preview", json={"config": {**s["config"], "capital_usd": 1500}})
        assert r2.status_code == 200, (s["id"], r2.text)
        assert r2.json()["plan"]["capital_usd"] == 1500
