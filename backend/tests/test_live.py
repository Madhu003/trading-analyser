"""Live Upstox feed: protobuf / JSON decoding, fan-out to app connections, key validation, sign-in."""
import asyncio
import json

from upstox_client.feeder.proto import MarketDataFeedV3_pb2 as pb

from app.handlers.live import KEY_RE, resolve
from app.services import live


def feed_bytes(prices: dict[str, tuple[float, float]]) -> bytes:
    r = pb.FeedResponse()
    for key, (ltp, cp) in prices.items():
        f = r.feeds[key]
        f.ltpc.ltp, f.ltpc.cp, f.ltpc.ltt = ltp, cp, 1765500000000
    return r.SerializeToString()


def test_decode_market_ltpc():
    out = live.decode_market(feed_bytes({"NSE_EQ|INE467B01029": (4012.5, 3990.0)}))
    assert out == {"NSE_EQ|INE467B01029": {"key": "NSE_EQ|INE467B01029", "ltp": 4012.5, "cp": 3990.0, "ltt": 1765500000000}}


def test_decode_portfolio_keeps_only_known_fields():
    raw = json.dumps({"update_type": "order", "order_id": "1", "status": "complete", "trading_symbol": "TCS",
                      "average_price": 4010, "user_id": "SECRET-USER", "access_token": "nope"})
    out = live.decode_portfolio(raw)
    assert out == {"update_type": "order", "order_id": "1", "status": "complete", "trading_symbol": "TCS", "average_price": 4010}
    assert live.decode_portfolio("not json") is None


def test_hub_fans_out_only_watched_keys(monkeypatch):
    monkeypatch.setattr(live.UpstoxSocket, "ensure_running", lambda self: None)
    monkeypatch.setattr(live.UpstoxSocket, "send", lambda self, payload: True)
    monkeypatch.setattr(live.LiveHub, "_watch", lambda self: None)
    hub = live.LiveHub()

    async def run():
        loop = asyncio.get_running_loop()
        a = hub.connect({"NSE_EQ|A"}, loop)
        b = hub.connect({"NSE_EQ|B"}, loop)
        assert hub.subscribed == {"NSE_EQ|A", "NSE_EQ|B"}
        hub._on_market(feed_bytes({"NSE_EQ|A": (10, 9), "NSE_EQ|B": (20, 19)}))
        hub._on_portfolio(json.dumps({"update_type": "order", "order_id": "7", "status": "complete"}))
        await asyncio.sleep(0)
        assert set(a.quotes) == {"NSE_EQ|A"} and set(b.quotes) == {"NSE_EQ|B"}
        assert a.events[0][0] == "order" and b.events[0][1]["order_id"] == "7"
        hub.disconnect(b)
        assert hub.subscribed == {"NSE_EQ|A"}, "unsubscribed when nobody watches it"
        c = hub.connect({"NSE_EQ|A"}, loop)
        assert c.quotes["NSE_EQ|A"]["ltp"] == 10, "a new app gets the latest price at once"

    asyncio.run(run())


def test_key_validation():
    assert KEY_RE.match("NSE_EQ|INE467B01029") and KEY_RE.match("NSE_INDEX|Nifty 50") and KEY_RE.match("NSE_FO|45450")
    assert not KEY_RE.match("NSE_EQ|x\nevent: hack") and not KEY_RE.match("nope")
    keys, _ = resolve("NSE_EQ|INE467B01029,bad key,NSE_FO|1", "", None)
    assert keys == {"NSE_EQ|INE467B01029", "NSE_FO|1"}


def test_live_requires_sign_in(anon):
    assert anon.get("/api/live").status_code == 401
