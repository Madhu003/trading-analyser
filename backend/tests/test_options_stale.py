"""An option position Upstox no longer lists (expired / squared off) must not stay OPEN in the app."""
from screener import options as opt
from screener.constants import ORDER_MODE_LIVE
from screener.settings import Settings


class NoPositionsBroker:
    def __init__(self, s):
        pass

    def positions(self):
        return []

    def trades(self):
        return []

    def order_status(self, oid):
        return None


def _row(**kw):
    return {"strategy": "ema", "mode": ORDER_MODE_LIVE, "segment": "option", "underlying": "NIFTY 50", "instrument_key": "NSE_FO|52817",
            "trading_symbol": "NIFTY 25950 PE 15 DEC 26", "option_type": "PE", "strike": 25950.0, "expiry": "2020-12-15", "lot_size": 65,
            "lots": 1, "qty": 65, "product": "I", "limit_price": 166.8, "entry_price": 155.65, "status": "OPEN",
            "created_at": "2020-12-10T09:25:47+05:30", "opened_at": "2020-12-10T09:25:47+05:30", **kw}


def test_expired_or_old_intraday_position_is_closed_but_a_live_carry_forward_one_is_kept(repos, monkeypatch):
    import screener.broker as broker
    monkeypatch.setattr(broker, "Broker", NoPositionsBroker)
    s = Settings.load()
    s.upstox_access_token = "x"
    svc = opt.OptionOrderService(s)
    svc.repos = repos
    svc.mode = ORDER_MODE_LIVE
    svc.paper = False
    stale = repos.options.add(_row())
    kept = repos.options.add(_row(expiry="2999-01-01", product="D", trading_symbol="NIFTY FUTURE-DATED"))
    assert svc.sync() == 1
    p = repos.options.get(stale)
    assert p["status"] == "CLOSED" and ("No longer in Upstox" in p["note"] or "expired" in p["note"])
    assert repos.options.get(kept)["status"] == "OPEN"
