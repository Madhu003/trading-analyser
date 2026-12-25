"""
Paper trading: the full order flow with virtual money. Upstox is never asked to place anything —
the order executor is swapped for PaperExecutor, and that is checked explicitly.
"""
from __future__ import annotations

import pytest

from screener.constants import ORDER_MODE_PAPER
from screener.options import OptionOrderService
from screener.orders import Check, OrderService, UpstoxOrderExecutor
from screener.paper import PaperAccount, PaperBook, PaperExecutor, TradingMode
from screener.settings import Settings
from tests.test_options import contracts, signal


@pytest.fixture
def paper(repos, universe):
    TradingMode.set(repos, ORDER_MODE_PAPER)
    PaperAccount(repos).reset(100_000)
    return repos


def stock_service(price=1000.0):
    svc = OrderService(Settings.load())
    svc._ltp = lambda stock: price
    return svc


def test_live_is_default_and_paper_uses_no_upstox_executor(repos, universe):
    assert TradingMode.get(repos) == "live"
    assert isinstance(OrderService(Settings.load()).executor, UpstoxOrderExecutor)
    TradingMode.set(repos, "paper")
    svc = OrderService(Settings.load())
    assert isinstance(svc.executor, PaperExecutor) and svc.paper
    with pytest.raises(ValueError):
        TradingMode.set(repos, "real-money-please")


def test_paper_52w_buy_watch_and_sell(paper):
    svc = stock_service(1000.0)
    pv = svc.preview("BUY", "TCS", qty=5, price=1000.0, stop_loss=900.0, target=1200.0)
    assert pv["mode"] == "paper" and pv["confirm_token"], pv["blocked_by"]
    assert "PAPER" in pv["steps"][0]
    funds = next(c for c in pv["checks"] if c["check"] == "Funds available")
    assert funds["ok"] and "virtual" in funds["detail"]

    row = svc.place(pv["confirm_token"])
    assert row["status"] == "PAPER_FILLED" and row["order_id"].startswith("PAPER-")
    pos = paper.tool_positions.all("paper")[0]
    assert pos["status"] == "OPEN" and pos["fill_price"] == 1000.0 and pos["mode"] == "paper"
    assert paper.tool_positions.all("live") == [], "paper positions never show up as live"
    assert paper.orders.all(mode="live") == []
    assert PaperAccount(paper).summary()["cash"] == 100_000 - 5000

    # price moves but no exit yet; then the target is hit
    assert PaperBook(paper).check_exits({"TCS": 1100.0}) == []
    assert PaperBook(paper).check_exits({"TCS": 1210.0})[0]["reason"] == "TGT Hit"
    closed = paper.tool_positions.all("paper")[0]
    assert closed["status"] == "CLOSED" and closed["pnl"] == 1000.0
    acct = PaperAccount(paper).summary()
    assert acct["cash"] == 101_000 and acct["realised_pnl"] == 1000 and acct["closed_trades"] == 1


def test_paper_stop_loss_and_manual_sell(paper):
    svc = stock_service(500.0)
    svc.place(svc.preview("BUY", "INFY", qty=10, price=500.0, stop_loss=450.0, target=700.0)["confirm_token"])
    assert PaperBook(paper).check_exits({"INFY": 449.0})[0]["reason"] == "SL Hit"
    assert paper.tool_positions.all("paper")[0]["pnl"] == -500.0

    svc = stock_service(2000.0)
    svc.place(svc.preview("BUY", "RELIANCE", qty=2, price=2000.0, stop_loss=1800.0, target=2600.0)["confirm_token"])
    svc = stock_service(2100.0)
    sell = svc.preview("SELL", "RELIANCE", qty=2)
    assert sell["confirm_token"], sell["blocked_by"]
    svc.place(sell["confirm_token"])
    rel = next(p for p in paper.tool_positions.all("paper") if p["symbol"] == "RELIANCE")
    assert rel["status"] == "CLOSED" and rel["pnl"] == 200.0


def test_paper_funds_are_enforced(paper):
    svc = stock_service(1000.0)
    svc.s.max_order_value = 10_000_000
    pv = svc.preview("BUY", "TCS", qty=200, price=1000.0, stop_loss=900.0, target=1200.0)   # ₹2,00,000 > ₹1,00,000
    assert "Funds available" in pv["blocked_by"] and "confirm_token" not in pv


def test_manual_order_value_cap_is_a_warning_but_autopilot_keeps_it(paper):
    svc = stock_service(1000.0)
    svc.s.max_order_value = 6_000
    auto = svc.preview("BUY", "TCS", qty=8, price=1000.0, stop_loss=900.0, target=1200.0)    # ₹8,000 > ₹6,000 cap
    assert "Order value cap" in auto["blocked_by"] and "confirm_token" not in auto, "autopilot callers stay strict"
    pv = svc.preview("BUY", "TCS", qty=8, price=1000.0, stop_loss=900.0, target=1200.0, manual=True)
    cap = next(c for c in pv["checks"] if c["check"] == "Order value cap")
    assert not cap["ok"] and not cap["blocking"] and "warning" in cap["detail"]
    assert pv["blocked_by"] == [] and pv["confirm_token"]
    # a technical problem still blocks a manual order: not enough money
    big = svc.preview("BUY", "TCS", qty=200, price=1000.0, stop_loss=900.0, target=1200.0, manual=True)
    assert big["blocked_by"] == ["Funds available"]


def test_preview_from_other_mode_is_refused(repos, universe):
    svc = stock_service(1000.0)       # live
    svc.guardrails.funds = lambda v: Check("Funds available", True, True, "fake")
    svc.guardrails.common = lambda sym, action=None: []      # market may be closed when the tests run
    svc.s.upstox_access_token = "x"
    svc.held_qty = lambda: {}
    pv = svc.preview("BUY", "TCS", qty=1, price=1000.0, stop_loss=900.0, target=1200.0)
    TradingMode.set(repos, "paper")    # switched after the preview
    from screener.orders import OrderError

    with pytest.raises(OrderError, match="switched"):
        stock_service().place(pv["confirm_token"])


def test_paper_options_buy_and_exit(paper):
    svc = OptionOrderService(Settings.load())
    assert svc.paper and svc.sync() == 0
    svc.client = type("C", (), {"ltp": lambda self, keys: {k: 80.0 for k in keys}})()
    svc.chain.contracts = lambda key: contracts()
    svc._send = lambda *a: (_ for _ in ()).throw(AssertionError("paper must never call Upstox"))
    pv = svc.preview_buy(signal(), lots=1)
    assert pv["mode"] == "paper" and pv["confirm_token"], pv["blocked_by"]
    row = svc.place(pv["confirm_token"])
    pos = paper.options.get(row["position_id"])
    assert pos["status"] == "OPEN" and pos["entry_price"] == 80.0 and pos["mode"] == "paper"
    svc.client = type("C", (), {"ltp": lambda self, keys: {k: 100.0 for k in keys}})()
    svc.s.upstox_access_token = "x"            # lets preview_exit ask for the (fake) live price
    svc.guard.market_open = lambda: Check("Market open", True, True, "fake")
    ex = svc.preview_exit(pos["id"])
    svc.place(ex["confirm_token"])
    done = paper.options.get(pos["id"])
    assert done["status"] == "CLOSED" and done["pnl"] == (100 - 80) * 75 and done["charges"] > 0
    assert paper.options.all("live") == []
    assert PaperAccount(paper).summary()["realised_pnl"] == round(1500 - done["charges"], 2)


def test_reset_wipes_only_paper(paper):
    paper.orders.add({"time": "2026-12-01T10:00:00", "mode": "live", "action": "BUY", "symbol": "TCS", "qty": 1})
    svc = stock_service(1000.0)
    svc.place(svc.preview("BUY", "TCS", qty=1, price=1000.0, stop_loss=900.0, target=1200.0)["confirm_token"])
    PaperAccount(paper).reset(50_000)
    assert paper.orders.all(mode="paper") == [] and paper.tool_positions.all("paper") == []
    assert len(paper.orders.all(mode="live")) == 1, "live orders are untouched"
    assert PaperAccount(paper).summary()["cash"] == 50_000


def test_books_separate_paper_from_live(paper):
    from app.services.books import BooksService

    svc = stock_service(1000.0)
    svc.place(svc.preview("BUY", "TCS", qty=1, price=1000.0, stop_loss=900.0, target=1200.0)["confirm_token"])
    PaperBook(paper).check_exits({"TCS": 1300.0})
    assert BooksService(paper).books(mode="paper")["summary"]["trades"] == 1
    assert BooksService(paper).books(mode="live")["summary"]["trades"] == 0


def test_tracker_labels_paper_orders(paper):
    from app.services.tracker import TrackerService

    svc = stock_service(1000.0)
    svc.place(svc.preview("BUY", "TCS", qty=1, price=1000.0, stop_loss=900.0, target=1200.0)["confirm_token"])
    o = TrackerService(paper).orders()["orders"][0]
    assert o["mode"] == "paper" and o["stage"] == "holding"
    assert o["steps"] == ["Paper order (virtual money)", "Bought", "Closed"] and o["done"] == 2


def test_paper_intraday_shares_buy_and_exit(paper):
    """EMA on a stock: intraday shares (not options), same preview -> confirm -> place flow."""
    svc = OptionOrderService(Settings.load())
    svc.client = type("C", (), {"ltp": lambda self, keys: {k: 1000.0 for k in keys}})()
    svc._send = lambda *a: (_ for _ in ()).throw(AssertionError("paper must never call Upstox"))
    sig = {"symbol": "TCS", "instrument_key": "NSE_EQ|INE467B01029", "last_price": 1000.0, "trend": "bullish",
           "fresh_cross": True, "timeframe": "5m", "last_cross": {"time": "2026-12-07T10:05", "bars_ago": 0}}
    with pytest.raises(Exception):
        svc.preview_equity_buy({**sig, "instrument_key": "NSE_INDEX|Nifty 50"}, qty=5)
    assert "Quantity" in svc.preview_equity_buy(sig, qty=0)["blocked_by"]
    pv = svc.preview_equity_buy(sig, qty=5)
    assert pv["confirm_token"], pv["blocked_by"]
    assert pv["plan"]["segment"] == "equity" and pv["plan"]["product"] == "I" and pv["plan"]["price"] == 1003.0
    row = svc.place(pv["confirm_token"])
    pos = paper.options.get(row["position_id"])
    assert pos["segment"] == "equity" and pos["status"] == "OPEN" and pos["entry_price"] == 1000.0
    assert "Not already holding" in svc.preview_equity_buy(sig, qty=5)["blocked_by"]
    # options aren't blocked by an open share position (one position per instrument)
    svc.client = type("C", (), {"ltp": lambda self, keys: {k: 1010.0 for k in keys}})()
    svc.s.upstox_access_token = "x"
    svc.guard.market_open = lambda: Check("Market open", True, True, "fake")
    svc.place(svc.preview_exit(pos["id"])["confirm_token"])
    done = paper.options.get(pos["id"])
    assert done["status"] == "CLOSED" and done["pnl"] == 50.0 and 0 < done["charges"] < 20, "equity charges, not option ones"


def test_gtt_prices_are_on_the_stock_tick():
    from screener.orders import equity_tick, to_tick
    assert equity_tick(150) == 0.01 and equity_tick(700) == 0.05 and equity_tick(3000) == 0.10
    assert equity_tick(7000) == 0.50 and equity_tick(15000) == 1.00 and equity_tick(38250) == 5.00
    assert equity_tick(4500) == 0.50, "near a band edge the coarser tick is used (still a valid multiple)"
    for price, stop, target in [(8343.0, 6911.0, 13363.2), (1800.55, 1260.385, 2880.88), (38250.0, 26775.0, 61200.0)]:
        tick = equity_tick(price)
        for v in (price, stop, target):
            r = to_tick(v, tick)
            assert abs(r / tick - round(r / tick)) < 1e-6, (v, tick, r)


def test_buy_plan_sends_tick_multiples(paper):
    svc = stock_service(8343.0)            # EICHERMOT-like price: Upstox wants multiples of 0.5
    pv = svc.preview("BUY", "TCS", qty=1, price=8352.0, stop_loss=6911.0, target=13363.2, manual=True)
    plan = pv["plan"]
    for k in ("price", "stop_loss", "target"):
        assert (plan[k] / 0.5) == int(plan[k] / 0.5), (k, plan[k])
    assert plan["target"] == 13363.0 and plan["stop_loss"] == 6911.0


def test_buy_plan_trailing_gap_defaults_and_limits(paper):
    svc = stock_service(1000.0)
    pv = svc.preview("BUY", "TCS", qty=2, price=1000.0, stop_loss=700.0, target=1600.0, manual=True)
    assert pv["plan"]["trailing_gap"] == 300.0, "default: the stop trails at its own starting distance"
    assert "trailing" in " ".join(pv["steps"]).lower() or pv["mode"] == "paper"
    off = svc.preview("BUY", "TCS", qty=2, price=1000.0, stop_loss=700.0, target=1600.0, manual=True, trail_pct=0)
    assert off["plan"]["trailing_gap"] == 0
    tight = svc.preview("BUY", "TCS", qty=2, price=1000.0, stop_loss=700.0, target=1600.0, manual=True, trail_pct=1)
    assert "Trailing stop-loss" in tight["blocked_by"], "₹10 < 10% of ₹300 (Upstox minimum)"
    ok = svc.preview("BUY", "TCS", qty=2, price=1000.0, stop_loss=700.0, target=1600.0, manual=True, trail_pct=10)
    assert ok["plan"]["trailing_gap"] == 100.0 and not ok["blocked_by"]


def test_paper_trailing_stop_exit(paper):
    from screener.paper import PaperBook
    svc = stock_service(1000.0)
    pv = svc.preview("BUY", "TCS", qty=2, price=1000.0, stop_loss=700.0, target=1600.0, manual=True, trail_pct=10)
    svc.place(pv["confirm_token"])
    assert PaperBook(paper).check_exits({"TCS": 1200.0}) == []        # new high: stop now 1,100
    out = PaperBook(paper).check_exits({"TCS": 1090.0})
    assert out and out[0]["reason"] == "TSL Hit" and out[0]["pnl"] == 200.0, out


def test_gtt_carries_trailing_gap():
    from screener.orders import UpstoxOrderExecutor
    sent = {}

    class Rule:
        def __init__(self, **kw):
            self.kw = kw

    class Sdk:
        GttRule = Rule

        @staticmethod
        def GttPlaceOrderRequest(**kw):
            sent.update(kw)
            return kw

        class OrderApiV3:
            def __init__(self, api):
                pass

            def place_gtt_order(self, body):
                return None

    class Client:
        def connect(self):
            return Sdk, None

    UpstoxOrderExecutor(Client()).buy_with_gtt({"qty": 1, "instrument_key": "NSE_EQ|X", "price": 1000.0, "target": 1600.0,
                                                "stop_loss": 700.0, "trailing_gap": 300.0})
    legs = {r.kw["strategy"]: r.kw for r in sent["rules"]}
    assert legs["STOPLOSS"]["trailing_gap"] == 300.0 and legs["TARGET"].get("trailing_gap") is None
