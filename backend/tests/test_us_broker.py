from __future__ import annotations

import gzip
import json

import pytest

from us import broker as B
from us.paper import UsPaperAccount
from us.broker import RateLimiter, UsApiError, UsBroker, Instruments

ROWS = [
    {"instrument_key": "US_EQ|AAPL", "trading_symbol": "AAPL", "fractionable": True, "tradable": True},
    {"instrument_key": "US_EQ|WHOLE", "trading_symbol": "WHOLE", "fractionable": False, "tradable": True},
    {"instrument_key": "US_EQ|HALT", "trading_symbol": "HALT", "fractionable": True, "tradable": False},
    {"instrument_key": "US_EQ|PENNY", "trading_symbol": "PENNY", "fractionable": True, "tradable": True},
]


class Transport:
    def __init__(self, http=200, js=None, exc=None):
        self.calls, self.http, self.js, self.exc = [], http, js, exc

    def __call__(self, method, url, headers, params, body, timeout):
        self.calls.append((method, url, headers, params, body))
        if self.exc:
            raise self.exc
        return self.http, self.js if self.js is not None else {"status": "success", "data": {"order_id": "abc-1"}}


@pytest.fixture
def inst(tmp_path):
    return Instruments(fetcher=lambda: gzip.compress(json.dumps(ROWS).encode()), path=tmp_path / "i.json")


def mk(inst, **kw):
    t = Transport(**kw)
    return UsBroker("SECRET-TOKEN", inst, transport=t, clock=lambda: 0.0, sleep=lambda s: None), t


def test_place_ok_body(inst):
    b, t = mk(inst)
    assert b.place("aapl", "buy", "limit", quantity=2.5, price=100.5, tag="t1") == "abc-1"
    m, url, h, _, body = t.calls[0]
    assert (m, url) == ("POST", "https://api.upstox.com/v2/us/order/place")
    assert body == {"instrument_key": "US_EQ|AAPL", "transaction_type": "BUY", "order_type": "LIMIT", "validity": "DAY",
                    "quantity": 2.5, "price": 100.5, "tag": "t1"}
    assert h["Authorization"] == "Bearer SECRET-TOKEN"


def test_place_amount_market(inst):
    b, t = mk(inst)
    b.place("AAPL", "BUY", "MARKET", amount=250.25)
    assert t.calls[0][4]["amount"] == 250.25 and "price" not in t.calls[0][4]


@pytest.mark.parametrize("kw", [
    dict(side="HOLD", order_type="MARKET", quantity=1, ref_price=100),
    dict(side="BUY", order_type="STOP", quantity=1, ref_price=100),
    dict(side="BUY", order_type="MARKET", ref_price=100),                                   # neither qty nor amount
    dict(side="BUY", order_type="MARKET", quantity=1, amount=100, ref_price=100),            # both
    dict(side="BUY", order_type="MARKET", quantity=1, price=100, ref_price=100),             # price on MARKET
    dict(side="BUY", order_type="LIMIT", quantity=1),                                        # LIMIT no price
    dict(side="BUY", order_type="LIMIT", quantity=1, price=0),
    dict(side="BUY", order_type="LIMIT", quantity=1, price=100.123),                         # 3 decimals >= 1
    dict(side="BUY", order_type="MARKET", quantity=1),                                       # no ref price
    dict(side="BUY", order_type="MARKET", quantity=0, ref_price=100),
    dict(side="BUY", order_type="MARKET", quantity=-1, ref_price=100),
    dict(side="BUY", order_type="MARKET", quantity=1.0000000001, ref_price=100),             # >9 decimals
    dict(side="BUY", order_type="MARKET", quantity=0.001, ref_price=100),                    # $0.10 < $1
    dict(side="BUY", order_type="MARKET", quantity=500, ref_price=100),                      # $50k > $40k
    dict(side="BUY", order_type="MARKET", amount=100.123),                                   # amount 3 decimals
    dict(side="BUY", order_type="MARKET", amount=0.5),
    dict(side="BUY", order_type="MARKET", amount=40000.01),
    dict(side="BUY", order_type="MARKET", quantity=1, ref_price=100, tag="x" * 41),
    dict(side="BUY", order_type="MARKET", quantity=float("nan"), ref_price=100),
])
def test_validation_rejects_before_http(inst, kw):
    b, t = mk(inst)
    with pytest.raises(ValueError):
        b.place("AAPL", **kw)
    assert t.calls == []


def test_instrument_rules(inst):
    b, t = mk(inst)
    for sym, kw in [("WHOLE", dict(quantity=1.5, ref_price=100)), ("WHOLE", dict(amount=100)),
                    ("HALT", dict(quantity=1, ref_price=100)), ("NOPE", dict(quantity=1, ref_price=100))]:
        with pytest.raises(ValueError):
            b.place(sym, "BUY", "MARKET", **kw)
    b.place("WHOLE", "BUY", "MARKET", quantity=2, ref_price=100)
    assert len(t.calls) == 1


def test_penny_price_precision(inst):
    b, t = mk(inst)
    b.place("PENNY", "BUY", "LIMIT", quantity=5000, price=0.5555)
    with pytest.raises(ValueError):
        b.place("PENNY", "BUY", "LIMIT", quantity=5000, price=0.55555)


def test_never_sell_more_than_held(inst):
    b, t = mk(inst)
    with pytest.raises(ValueError):
        b.place("AAPL", "SELL", "MARKET", quantity=3, ref_price=100, holdings={"AAPL": 2})
    with pytest.raises(ValueError):
        b.place("AAPL", "SELL", "MARKET", quantity=3, ref_price=100, holdings=[])
    with pytest.raises(ValueError):                         # amount SELL checked via ref price: 300/100 = 3 > 2
        b.place("AAPL", "SELL", "MARKET", amount=300, ref_price=100, holdings=[{"trading_symbol": "AAPL", "available_quantity": 2}])
    assert t.calls == []
    b.place("AAPL", "SELL", "MARKET", quantity=2, ref_price=100, holdings=[{"trading_symbol": "AAPL", "available_quantity": 2}])
    assert len(t.calls) == 1


@pytest.mark.parametrize("code,http,placed", [
    ("UDAPI1304", 400, False), ("UDAPI1306", 400, False), ("UDAPI1300", 400, False), ("UDAPI1301", 400, False),
    ("UDAPI1316", 403, False), ("UDAPI1317", 423, False), ("UDAPI1318", 423, False), ("UDAPI1322", 423, False),
    ("UDAPI100500", 400, False), ("UDAPI1319", 500, True)])
def test_error_mapping(inst, code, http, placed):
    b, t = mk(inst, http=http, js={"status": "error", "errors": [{"errorCode": code, "message": "boom"}]})
    with pytest.raises(UsApiError) as e:
        b.place("AAPL", "BUY", "MARKET", amount=100)
    assert (e.value.code, e.value.http, e.value.message, e.value.maybe_placed) == (code, http, "boom", placed)
    assert len(t.calls) == 1                                 # never retried
    assert "SECRET-TOKEN" not in str(e.value)


def test_unknown_5xx_on_place_is_maybe_placed(inst):
    b, _ = mk(inst, http=502, js={})
    with pytest.raises(UsApiError) as e:
        b.place("AAPL", "BUY", "MARKET", amount=100)
    assert e.value.code == "HTTP502" and e.value.maybe_placed


def test_timeout_after_send_maybe_placed_but_reads_not(inst):
    class ReadTimeout(Exception): pass
    class ConnectTimeout(Exception): pass
    b, t = mk(inst, exc=ReadTimeout("x"))
    with pytest.raises(UsApiError) as e:
        b.place("AAPL", "BUY", "MARKET", amount=100)
    assert e.value.maybe_placed and len(t.calls) == 1
    with pytest.raises(UsApiError) as e:
        b.holdings()
    assert not e.value.maybe_placed
    b2, _ = mk(inst, exc=ConnectTimeout("x"))
    with pytest.raises(UsApiError) as e:
        b2.place("AAPL", "BUY", "MARKET", amount=100)
    assert not e.value.maybe_placed


def test_success_without_order_id_flagged(inst):
    b, _ = mk(inst, js={"status": "success", "data": {}})
    with pytest.raises(UsApiError) as e:
        b.place("AAPL", "BUY", "MARKET", amount=100)
    assert e.value.maybe_placed


def test_read_endpoints_paths(inst):
    b, t = mk(inst, js={"status": "success", "data": [{"x": 1}]})
    b.transport = Transport(js={"status": "success", "data": {"order_id": "abc-1"}}); t = b.transport
    assert b.cancel("abc-1") == "abc-1"
    t.js = {"status": "success", "data": [{"x": 1}]}
    b.order_book(tag="t"); b.order("abc-1"); b.holdings(); b.holidays("2026-12-25"); b.holidays()
    got = [(c[0], c[1].replace(B.BASE, ""), c[3]) for c in t.calls]
    assert got == [("DELETE", "/order/cancel", {"order_id": "abc-1"}), ("GET", "/order/retrieve-all", {"tag": "t"}),
                   ("GET", "/order/details", {"order_id": "abc-1"}), ("GET", "/portfolio/holdings", None),
                   ("GET", "/market/holidays/2026-12-25", None), ("GET", "/market/holidays", None)]
    for bad in ("", "a/b", "x y", None):
        with pytest.raises(ValueError):
            b.cancel(bad)
    with pytest.raises(ValueError):
        b.holidays("12/25/2026")


def test_estimate_and_funds(inst):
    b, t = mk(inst, js={"status": "success", "data": {"total_charges": 1}})
    b.estimate("AAPL", "buy", "market", 2, price=100)
    m, url, _, _, body = t.calls[0]
    assert url.endswith("/order/estimate") and body["price"] == 100.0 and body["quantity"] == 2 and "validity" not in body
    assert b.funds() == {"total_charges": 1}


def test_is_open_fails_closed(inst):
    b, _ = mk(inst, js={"status": "success", "data": {"status": "NORMAL_OPEN"}})
    assert b.is_open() is True
    b, _ = mk(inst, js={"status": "success", "data": {"status": "NORMAL_CLOSE"}})
    assert b.is_open() is False
    b, _ = mk(inst, exc=OSError())
    assert b.is_open() is False


def test_rate_limiter_fake_clock():
    now = [0.0]
    slept = []

    def sleep(s):
        slept.append(s); now[0] += s

    rl = RateLimiter(3, clock=lambda: now[0], sleep=sleep)
    for _ in range(3):
        rl.acquire()
    assert slept == []                       # burst of 3
    rl.acquire()
    assert slept and abs(now[0] - 1 / 3) < 1e-6
    for _ in range(5):
        rl.acquire()
    assert now[0] >= 2.0 - 1e-6              # 9 calls need ~2s at 3/s after the initial burst


def test_broker_uses_separate_buckets(inst):
    b, _ = mk(inst)
    assert b.order_limit.rate == 3 and b.read_limit.rate == 10


def test_fee_and_min():
    assert B.fee_estimate(100)["fee"] == 1.0 and B.fee_estimate(5000)["fee"] == 5.0 and "note" in B.fee_estimate(1)
    assert B.min_sensible_order() == 1000


def test_instruments_cache_and_fallback(tmp_path):
    n = []
    now = [1000.0]
    path = tmp_path / "c.json"

    def fetch():
        n.append(1)
        if len(n) > 1:
            raise OSError("down")
        return gzip.compress(json.dumps(ROWS).encode())

    i = Instruments(fetcher=fetch, path=path, clock=lambda: now[0], max_age=100)
    assert i.fractionable("aapl") and not i.fractionable("WHOLE") and i.tradable("AAPL") and not i.tradable("HALT")
    assert i.get("NOPE") is None and not i.fractionable("NOPE")
    import os
    os.utime(path, (1000, 1000))
    now[0] = 1050; i.get("AAPL"); assert len(n) == 1          # fresh
    now[0] = 2000
    i2 = Instruments(fetcher=fetch, path=path, clock=lambda: now[0], max_age=100)
    assert i2.get("AAPL") and len(n) == 2                      # refresh failed -> stale cache used


def test_instruments_no_cache_no_network(tmp_path):
    def down():
        raise OSError("x")
    with pytest.raises(UsApiError):
        Instruments(fetcher=down, path=tmp_path / "n.json").get("AAPL")


# ----------------------------------------------------------------------- paper account


def test_buy_sell_fees_persist(repos):
    a = UsPaperAccount(repos)
    e = a.buy("AAPL", usd=1000, price=100)
    assert e["qty"] == 10 and e["fee"] == 1.0
    assert a.state()["cash"] == pytest.approx(10_000 - 1001)
    b = UsPaperAccount(repos)                                   # new object, same db: persisted
    assert b.state()["holdings"]["AAPL"]["qty"] == 10
    s = b.sell("AAPL", qty=4, price=110)
    assert s["pnl"] == pytest.approx(40 - 1.0) and b.state()["holdings"]["AAPL"]["qty"] == 6
    b.sell("AAPL", price=110)
    st = b.state()
    assert "AAPL" not in st["holdings"] and len(st["ledger"]) == 3
    assert st["cash"] == pytest.approx(10_000 - 1001 + 440 - 1 + 660 - 1)


def test_rules(repos):
    a = UsPaperAccount(repos)
    with pytest.raises(ValueError):
        a.sell("AAPL", qty=1, price=100)                         # no short
    a.buy("AAPL", qty=10, price=100)
    for fn in (lambda: a.sell("AAPL", qty=11, price=100), lambda: a.buy("AAPL", usd=0.5, price=100),
               lambda: a.buy("AAPL", usd=40_001, price=100), lambda: a.buy("AAPL", price=100),
               lambda: a.buy("AAPL", usd=10, qty=1, price=100), lambda: a.buy("AAPL", usd=100, price=0),
               lambda: a.buy("NVDA", usd=20_000, price=100)):     # cash
        with pytest.raises(ValueError):
            fn()
    assert a.state()["cash"] == pytest.approx(10_000 - 1001)


def test_fractional_avg_equity_reset_cap(repos):
    a = UsPaperAccount(repos)
    a.buy("AAPL", usd=1000, price=300)
    a.buy("AAPL", usd=1000, price=100)
    h = a.state()["holdings"]["AAPL"]
    assert h["qty"] == pytest.approx(1000 / 300 + 10) and h["avg"] == pytest.approx(2000 / h["qty"])
    assert a.equity({"AAPL": 200}) == pytest.approx(a.state()["cash"] + h["qty"] * 200, abs=0.01)
    a.reset(5000)
    assert a.state()["cash"] == 5000 and a.state()["holdings"] == {}
    st = a.state()
    st["ledger"] = [{}] * 2500
    a._save(st)
    assert len(a.state()["ledger"]) == 2000
