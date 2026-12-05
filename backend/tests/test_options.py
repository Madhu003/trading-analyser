"""
EMA options: contract choice, guardrails, confirm tokens, the buy -> fill -> exit -> close lifecycle,
and how it shows in the tracker and the books. Upstox is faked — nothing is sent anywhere.
Run:  .venv/bin/python -m tests.test_options
"""
from __future__ import annotations

from datetime import date, timedelta

import screener.options as opt
from app.services.books import BooksService
from app.services.tracker import TrackerService
from screener.orders import Check, ConfirmationTokens, OrderError, OrderService
from screener.settings import Settings
from tests.temp_schema import temp_schema

TODAY = date.today()
E1, E2 = (TODAY + timedelta(days=2)).isoformat(), (TODAY + timedelta(days=9)).isoformat()


def contracts():
    out = []
    for exp in (E1, E2):
        for k in range(25500, 26001, 50):
            for t in ("CE", "PE"):
                out.append({"instrument_key": f"NSE_FO|{t}{k}{exp}", "trading_symbol": f"NIFTY {k} {t} {exp}", "option_type": t,
                            "strike": float(k), "expiry": exp, "lot_size": 75, "tick_size": 0.05})
    return out


def signal(trend="bullish", fresh=True):
    return {"symbol": "NIFTY 50", "instrument_key": "NSE_INDEX|Nifty 50", "last_price": 25712.0, "trend": trend,
            "fresh_cross": fresh, "timeframe": "15m", "last_cross": {"time": "2026-12-04T14:45", "bars_ago": 0 if fresh else 9}}


class FakeClient:
    price = 101.37

    def ltp(self, keys):
        return {k: self.price for k in keys}


class FakeBroker:
    status = {}

    def __init__(self, s):
        pass

    def order_status(self, oid):
        return self.status.get(oid)

    def positions(self):
        return []

    def trades(self):
        return []


def service(s):
    svc = opt.OptionOrderService(s)
    svc.client = FakeClient()
    svc.chain.contracts = lambda key: contracts()
    svc.guard.funds = lambda v: Check("Funds available", True, True, "fake")
    svc.guard.market_open = lambda: Check("Market open", True, True, "fake")
    svc.guard.common = lambda sym, action=None: [Check("Market open", True, True, "fake")]
    return svc


def main():
    # contract picking
    c = contracts()
    p = opt.OptionChain.pick(c, 25712, "CE")
    assert (p["strike"], p["expiry"]) == (25700, E1), p
    assert opt.OptionChain.pick(c, 25712, "CE", offset=2)["strike"] == 25800, "calls go OTM upwards"
    assert opt.OptionChain.pick(c, 25712, "PE", offset=2)["strike"] == 25600, "puts go OTM downwards"
    assert opt.OptionChain.pick(c, 25712, "PE", expiry="next")["expiry"] == E2
    assert opt.tick_round(101.37 * 1.01, 0.05, up=True) == 102.4 and opt.tick_round(99.99, 0.05, up=False) == 99.95
    assert 60 < opt.estimate_charges(7500, 9000) < 120
    print("contracts OK: ATM, OTM for CE/PE, next expiry, tick rounding, charges")

    with temp_schema() as repos:
        s = Settings.load()
        svc = service(s)
        opt.now_ist = lambda: __import__("datetime").datetime.now(opt.IST)

        pv = svc.preview_buy(signal(), lots=1)
        assert pv["plan"]["option_type"] == "CE" and pv["plan"]["qty"] == 75 and pv["plan"]["price"] == 102.4
        assert pv["plan"]["value"] == round(102.4 * 75, 2) and pv["confirm_token"], pv["blocked_by"]
        assert svc.preview_buy(signal("bearish"))["plan"]["option_type"] == "PE"
        warn = svc.preview_buy(signal(fresh=False), option_type="PE")
        assert warn["confirm_token"], "late entry / against-trend are warnings, not blocks"
        assert {c["check"]: c["ok"] for c in warn["checks"]}["Follows the signal"] is False
        assert svc.preview_buy(signal(), lots=3)["blocked_by"] == ["Lots", "Premium cap"], "3 lots > max 2 and > ₹15k"
        svc.client.price = 250
        assert "Premium cap" in svc.preview_buy(signal(), lots=1)["blocked_by"], "75 x 252.5 > ₹15,000"
        svc.client.price = 101.37
        print("preview OK: CE on bullish, PE on bearish, warnings vs blocks, lot and premium caps")

        # a 52-week order can't redeem an option token, and vice versa
        tok = svc.preview_buy(signal())["confirm_token"]
        try:
            OrderService.place(OrderService.__new__(OrderService), tok)
            raise AssertionError("52-week place accepted an option token")
        except OrderError:
            pass
        stock_tok = ConfirmationTokens.issue({"action": "BUY", "symbol": "TCS", "plan": {"qty": 1}})
        try:
            svc.place(stock_tok)
            raise AssertionError("option place accepted a 52-week token")
        except OrderError:
            pass

        # buy -> pending -> filled -> exit -> closed
        sent = []
        svc._send = lambda plan, side: sent.append((side, plan["qty"], plan["price"])) or f"ORD{len(sent)}"
        placed = svc.place(svc.preview_buy(signal())["confirm_token"])
        try:
            svc.place(tok)    # tokens are single-use: tok was consumed above
            raise AssertionError("token reused")
        except OrderError:
            pass
        assert sent == [("BUY", 75, 102.4)]
        pos_id = placed["position_id"]
        assert svc.preview_buy(signal())["blocked_by"] == ["One EMA position at a time"]
        opt_broker = __import__("screener.broker", fromlist=["Broker"])
        real_broker = opt_broker.Broker
        opt_broker.Broker = FakeBroker
        try:
            FakeBroker.status = {"ORD1": {"status": "complete", "avg_price": 101.9}}
            assert svc.sync() == 1 and repos.options.get(pos_id)["status"] == "OPEN"
            ex = svc.preview_exit(pos_id)
            assert ex["plan"]["price"] == 100.35 and ex["confirm_token"], ex
            svc.place(ex["confirm_token"])
            assert sent[-1] == ("SELL", 75, 100.35) and repos.options.get(pos_id)["status"] == "EXITING"
            FakeBroker.status["ORD2"] = {"status": "complete", "avg_price": 120.0}
            svc.sync()
        finally:
            opt_broker.Broker = real_broker
        p = repos.options.get(pos_id)
        assert p["status"] == "CLOSED" and p["pnl"] == round((120 - 101.9) * 75, 2) and p["charges"] > 0
        print("lifecycle OK: limit buy -> filled at 101.90 -> limit sell -> closed, P&L", p["pnl"], "charges", p["charges"])

        t = {o["action"]: o for o in TrackerService(repos).orders()["orders"]}
        assert t["BUY"]["stage"] == "closed" and t["BUY"]["steps"] == ["Sent to Upstox", "Bought", "Sold"] and t["BUY"]["strategy"] == "ema"
        assert t["SELL"]["stage"] == "filled"
        b = BooksService(repos).books()
        e = next(x for x in b["entries"] if x["id"] == f"o-{pos_id}")
        assert e["strategy"] == "ema" and e["amount"] == round(p["pnl"] - p["charges"], 2)
        assert b["summary"]["by_strategy"][0]["strategy"] == "ema"
        print("tracker + books OK: option orders tracked, closed trade booked under EMA after charges")

        # a rejected buy is recorded as FAILED and raises
        def boom(plan, side):
            raise RuntimeError("UDAPI1154 static IP")
        svc._send = boom
        try:
            svc.place(svc.preview_buy(signal())["confirm_token"])
            raise AssertionError("no error")
        except OrderError as e:
            assert "static IP" in str(e)
        assert repos.orders.all()[0]["status"] == "FAILED"
        print("failure OK: rejected order logged as FAILED")
    print("options tests passed")


if __name__ == "__main__":
    main()


def test_options_suite():
    """The original end-to-end checks of this file, run by pytest."""
    main()
