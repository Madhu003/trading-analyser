"""Crypto by hand: preview → confirm → place, paper (virtual account) and live (fake Mudrex)."""
import pytest

from crypto import manual
from crypto.bot import StateStore
from crypto.manual import ManualCrypto
from screener.constants import ORDER_MODE_LIVE, ORDER_MODE_PAPER
from screener.orders import OrderError

PRICE = {"BTCUSDT": 50_000.0}


@pytest.fixture
def paper(repos):
    return ManualCrypto(repos, ORDER_MODE_PAPER, StateStore(repos), price=lambda s: PRICE[s])


def test_paper_open_needs_confirm_then_stop_loss_closes(paper):
    pv = paper.preview_open({"symbol": "btcusdt", "side": "LONG", "margin": 3000, "leverage": 2, "stop_loss_pct": 2})
    assert not pv["blocked_by"], pv["checks"]
    assert pv["plan"]["quantity"] == "0.001" and pv["plan"]["stop_loss"] == "49000.0"
    assert paper.positions()["positions"] == []                       # nothing until confirmed
    out = paper.place_open(pv["confirm_token"])
    assert out["positions"][0]["side"] == "LONG" and out["balance"] < 100_000
    with pytest.raises(OrderError):
        paper.place_open(pv["confirm_token"])                          # one-time token
    assert "No open position" in paper.preview_open({"symbol": "BTCUSDT", "side": "SHORT", "margin": 3000,
                                                      "leverage": 2, "stop_loss_pct": 2})["blocked_by"]
    PRICE["BTCUSDT"] = 48_900.0
    assert paper.check_paper_stops() == ["BTCUSDT"]
    st = paper.positions()
    assert st["positions"] == [] and st["closed"][0]["reason"] == "Stop-loss" and st["closed"][0]["pnl"] < 0
    PRICE["BTCUSDT"] = 50_000.0


def test_paper_close_by_hand(paper):
    paper.place_open(paper.preview_open({"symbol": "BTCUSDT", "side": "SHORT", "margin": 3000, "leverage": 2, "stop_loss_pct": 5})["confirm_token"])
    PRICE["BTCUSDT"] = 49_000.0
    pv = paper.preview_close("BTCUSDT")
    assert not pv["blocked_by"] and pv["plan"]["pnl"] > 0
    st = paper.place_close(pv["confirm_token"])
    assert st["positions"] == [] and st["closed"][0]["pnl"] > 0
    PRICE["BTCUSDT"] = 50_000.0


def test_limits_block(paper):
    pv = paper.preview_open({"symbol": "BTCUSDT", "side": "LONG", "margin": 999_999, "leverage": 50, "stop_loss_pct": 0})
    assert {"Leverage", "Margin", "Funds", "Stop-loss"} <= set(pv["blocked_by"]) and "confirm_token" not in pv
    with pytest.raises(OrderError):
        paper.preview_open({"symbol": "BTCUSDT", "side": "UP", "margin": 1000})


def test_mode_switch_invalidates_token(repos, paper):
    pv = paper.preview_open({"symbol": "BTCUSDT", "side": "LONG", "margin": 3000, "leverage": 2, "stop_loss_pct": 2})
    live = ManualCrypto(repos, ORDER_MODE_LIVE, StateStore(repos), price=lambda s: PRICE[s])
    with pytest.raises(OrderError, match="switched"):
        live.place_open(pv["confirm_token"])


def test_live_sends_isolated_order_with_exchange_stop(repos, monkeypatch):
    sent = {}

    class FakeEx:
        def balance(self): return 10_000.0
        def asset(self, s): return {"quantity_step": "0.001", "price_step": "0.1", "min_contract": "0.001", "min_notional_value": "5", "max_leverage": "50"}
        def position(self, s): return None
        def positions(self): return []
        def leverage(self, s): return sent.get("lev")
        def set_leverage(self, s, lev, mt): sent["lev"] = {"leverage": str(lev), "margin_type": mt}; return sent["lev"]
        def place_order(self, s, payload): sent["order"] = (s, payload); return {"order_id": "o1"}

    m = ManualCrypto(repos, ORDER_MODE_LIVE, StateStore(repos), price=lambda s: PRICE[s])
    monkeypatch.setattr(m, "_live", lambda: FakeEx())
    pv = m.preview_open({"symbol": "BTCUSDT", "side": "LONG", "margin": 3000, "leverage": 2, "stop_loss_pct": 2})
    assert not pv["blocked_by"], pv["checks"]
    assert "order" not in sent
    m.place_open(pv["confirm_token"])
    sym, payload = sent["order"]
    assert sym == "BTCUSDT" and sent["lev"] == {"leverage": "2", "margin_type": "ISOLATED"}
    assert payload["is_stoploss"] and payload["stoploss_price"] == "49000.0" and payload["trigger_type"] == "MARKET"


def test_api_routes(client, monkeypatch):
    from screener.paper import TradingMode
    monkeypatch.setattr(manual, "live_price", lambda s: 50_000.0)
    monkeypatch.setattr(ManualCrypto.__init__, "__defaults__", (None, lambda s: 50_000.0))
    client.post("/api/trading/mode", json={"mode": "paper"})
    r = client.post("/api/crypto/manual/preview", json={"symbol": "BTCUSDT", "side": "LONG", "margin": 3000, "leverage": 2, "stop_loss_pct": 2})
    assert r.status_code == 200, r.text
    assert client.post("/api/crypto/manual/place", json={"confirm_token": "bad"}).status_code == 422


def test_paper_trailing_stop_follows_the_price_and_closes(repos):
    """A LONG opened by hand with a 2% trailing stop: the stop follows the best price, then the drop closes it."""
    prices = {"BTCUSDT": 100.0}
    m = ManualCrypto(repos, ORDER_MODE_PAPER, StateStore(repos), price=lambda s: prices[s])
    pv = m.preview_open({"symbol": "BTCUSDT", "side": "LONG", "margin": 5000, "leverage": 1, "stop_loss_pct": 3, "trail_pct": 2})
    assert not pv["blocked_by"], pv["checks"]
    m.place_open(pv["confirm_token"])
    prices["BTCUSDT"] = 110.0
    assert m.trail_stops() == ["BTCUSDT"]
    pos = m.positions()["positions"][0]
    assert float(pos["stop_loss"]) == 107.8, pos            # 2 % below 110
    prices["BTCUSDT"] = 107.0
    assert m.check_paper_stops() == ["BTCUSDT"]
    assert m.positions()["positions"] == []
