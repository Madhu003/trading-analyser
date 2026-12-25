"""Crypto futures (Mudrex): indicators without lookahead, the backtest, the bot's order safety, and the API."""
import json

import numpy as np
import pandas as pd
import pytest

from crypto import config as ccfg
from crypto.backtester import add_indicators, backtest, closed_only, latest_signal
from crypto.bot import CryptoBot, DryRunExchange, LiveExchange, StateStore
from crypto.config import CryptoConfig, SecretStore

H = 3600
T0 = 1_700_000_000 // H * H


def candles(close: np.ndarray, t0: int = T0) -> pd.DataFrame:
    ts = t0 + np.arange(len(close)) * H
    c = np.asarray(close, float)
    o = np.r_[c[0], c[:-1]]
    return pd.DataFrame({"ts": ts, "time": pd.to_datetime(ts, unit="s", utc=True), "open": o,
                         "high": np.maximum(o, c) * 1.002, "low": np.minimum(o, c) * 0.998, "close": c, "volume": 1.0})


def uptrend_with_pullbacks(n: int = 700) -> np.ndarray:
    x = np.arange(n)
    return 100 + x * 0.15 + 4 * np.sin(x / 9)          # rising, with swings that cross the 9/21 EMAs


def cut_at_last(df: pd.DataFrame, col: str) -> pd.DataFrame:
    d = add_indicators(df, CryptoConfig(strategy="ema", timeframe="1h"))
    i = int(np.flatnonzero(d[col].to_numpy())[-1])
    return df.iloc[: i + 1].reset_index(drop=True)


# ─────────────────────────────────────────────────────────────── indicators / backtest
def test_signals_never_look_ahead():
    df = candles(uptrend_with_pullbacks())
    full = add_indicators(df, CryptoConfig(strategy="ema", timeframe="1h"))
    for i in (250, 400, 650):
        part = add_indicators(df.iloc[: i + 1], CryptoConfig(strategy="ema", timeframe="1h"))
        cols = ["ema_fast", "ema_slow", "ema_trend", "atr", "long_entry", "short_entry"]
        pd.testing.assert_frame_equal(part[cols].iloc[-1:].reset_index(drop=True), full[cols].iloc[i:i + 1].reset_index(drop=True))
    assert not full["long_entry"].iloc[:200].any(), "no entries before the 200 EMA exists"
    assert full["long_entry"].any() and not full["short_entry"].any(), "an uptrend only gives longs (close > EMA200)"


def test_forming_candle_is_dropped():
    df = candles(np.linspace(100, 110, 10))
    now = T0 + 9 * H + 1800                              # half way through the 10th candle
    assert len(closed_only(df, H, now)) == 9
    assert len(closed_only(df, H, T0 + 10 * H)) == 10


def test_backtest_trades_next_open_with_fees():
    df = candles(uptrend_with_pullbacks())
    r = backtest(df, CryptoConfig(strategy="ema", timeframe="1h"), 10_000)
    m = r["metrics"]
    assert m["total_trades"] > 3 and m["shorts"] == 0
    d = add_indicators(df, CryptoConfig(strategy="ema", timeframe="1h"))
    first = r["trades"][0]
    sig_i = int(np.flatnonzero(d["long_entry"].to_numpy())[0])
    assert first["entry_time"] == df["time"].iloc[sig_i + 1].isoformat(), "signal at a close → fill at the next open"
    assert first["entry"] > df["open"].iloc[sig_i + 1], "slippage against us"
    assert all(t["fees"] > 0 for t in r["trades"])
    free = backtest(df, CryptoConfig(strategy="ema", timeframe="1h", fee_round_trip_pct=0, slippage_pct=0), 10_000)["metrics"]
    assert free["net_return_pct"] > m["net_return_pct"]


def test_stop_loss_and_gap_fill():
    c = np.r_[uptrend_with_pullbacks(700)]
    df = cut_at_last(candles(c), "long_entry")
    last = df["close"].iloc[-1]
    crash = candles(np.r_[df["close"].to_numpy(), last * 1.001, last * 0.80, last * 0.79])
    i = len(df) + 1                                       # the candle after the entry candle OPENS far below the stop
    crash.loc[i, ["open", "high"]] = last * 0.81, last * 0.815
    r = backtest(crash, CryptoConfig(strategy="ema", timeframe="1h", trail_mult=0), 10_000)
    t = next(t for t in r["trades"] if t["entry_time"] == crash["time"].iloc[len(df)].isoformat())
    assert t["reason"].startswith("Stop-loss") and "gap" in t["reason"]
    assert t["exit"] < t["stop"]


def test_trailing_stop_locks_in_a_rise():
    c = np.r_[uptrend_with_pullbacks(700)]
    df = cut_at_last(candles(c), "long_entry")
    last = df["close"].iloc[-1]
    path = [last * (1 + 0.01 * k) for k in range(1, 16)] + [last * 1.15 * 0.9]   # +15 %, then a 10 % drop
    run = lambda m: backtest(candles(np.r_[df["close"].to_numpy(), path]), CryptoConfig(strategy="ema", timeframe="1h", trail_mult=m), 10_000)
    entry_t = candles(np.r_[df["close"].to_numpy(), path])["time"].iloc[len(df)].isoformat()
    trailed = next(t for t in run(1.0)["trades"] if t["entry_time"] == entry_t)
    assert trailed["reason"].startswith("Trailing stop") and trailed["exit"] > trailed["entry"], trailed
    fixed = next(t for t in run(0)["trades"] if t["entry_time"] == entry_t)
    assert not fixed["reason"].startswith("Trailing"), "trail_mult 0 = the old fixed stop"


def test_trailing_stop_only_tightens():
    from crypto.risk import trailing_stop
    assert trailing_stop("LONG", best=110, gap=5, cur=100, pstep=0.01) == 105
    assert trailing_stop("LONG", best=104, gap=5, cur=100, pstep=0.01) is None, "99 would loosen it"
    assert trailing_stop("LONG", best=105.05, gap=5, cur=100, pstep=0.01) is None, "too small a move to bother the exchange"
    assert trailing_stop("SHORT", best=90, gap=5, cur=100, pstep=0.01) == 95
    assert trailing_stop("SHORT", best=96, gap=5, cur=100, pstep=0.01) is None


# ─────────────────────────────────────────────────────────────── the bot
class FakeKV:
    def __init__(self):
        self.d = {}

    def get(self, k):
        return self.d.get(k, (None, None))

    def set(self, k, v):
        self.d[k] = (v, "2026-12-12T00:00:00")

    def delete(self, k):
        self.d.pop(k, None)


class FakeRepos:
    def __init__(self):
        self.kv = FakeKV()


class FakeLive:
    """Records what a live exchange would be asked to do."""

    def __init__(self, positions=None, leverage=None, asset=None):
        self.pos = positions or {}
        self.lev = leverage
        self.calls = []
        self.a = asset or {"quantity_step": "0.001", "price_step": "0.1", "min_contract": "0.001", "max_contract": "100",
                           "min_notional_value": "5", "max_leverage": "100"}

    def balance(self):
        return 50_000.0

    def positions(self):
        return list(self.pos.values())

    def position(self, s):
        return self.pos.get(s)

    def asset(self, s):
        return self.a

    def leverage(self, s):
        return self.lev

    def set_leverage(self, s, lev, mt):
        self.calls.append(("set_leverage", s, lev, mt))
        self.lev = {"leverage": str(lev), "margin_type": mt}
        return self.lev

    def place_order(self, s, payload):
        self.calls.append(("order", s, payload))
        self.pos[s] = {"id": "p1", "symbol": s, "order_type": payload["order_type"], "status": "OPEN"}
        return {"order_id": "o1", "position_id": "p1", "status": "CREATED"}

    def close_position(self, pos, price=None, reason=""):
        self.calls.append(("close", pos["symbol"]))
        self.pos.pop(pos["symbol"], None)
        return {"status": "CREATED"}

    def wait_closed(self, s, tries=6):
        return s not in self.pos

    def check_stops(self, *a):
        return None


def started_bot(df: pd.DataFrame, ex=None, **cfg):
    store = StateStore(FakeRepos())
    conf = CryptoConfig.from_dict({"strategy": "ema", "timeframe": "1h", "symbols": ["BTCUSDT"], **cfg})
    store.update(lambda st: st.update(running=True, config=conf.to_dict()))
    bot = CryptoBot(store, fetch=lambda *a, **k: df, exchange=ex)
    return bot, store


def now_after(df: pd.DataFrame) -> float:
    return float(df["ts"].iloc[-1] + H + 2)


def test_live_entry_sets_isolated_leverage_and_attaches_stop_loss():
    df = cut_at_last(candles(uptrend_with_pullbacks()), "long_entry")
    ex = FakeLive()
    bot, store = started_bot(df, ex, dry_run=False, leverage=2)
    bot.tick(now_after(df))
    assert ex.calls[0] == ("set_leverage", "BTCUSDT", 2, "ISOLATED"), "isolated + leverage before the order"
    kind, sym, payload = ex.calls[1]
    sig = latest_signal(add_indicators(df, CryptoConfig(strategy="ema", timeframe="1h")))
    assert payload["order_type"] == "LONG" and payload["trigger_type"] == "MARKET" and payload["is_stoploss"] is True
    assert float(payload["stoploss_price"]) == pytest.approx(sig["close"] - 2 * sig["atr"], abs=0.11)
    assert payload["client_order_id"].startswith("e921-BTCUSDT-")
    # margin cap: qty × price / leverage ≤ ₹5,000 at the configured USDT/INR rate
    assert float(payload["quantity"]) * sig["close"] * ccfg.USDT_INR / 2 <= ccfg.MAX_MARGIN_INR + 1
    events = store.load()["events"]
    assert any("Placing LONG" in e["message"] and e.get("data", {}).get("is_stoploss") for e in events), "payload logged"

    bot.tick(now_after(df) + 30)                          # same candle again: nothing new
    assert len([c for c in ex.calls if c[0] == "order"]) == 1


def test_existing_position_is_never_duplicated():
    df = cut_at_last(candles(uptrend_with_pullbacks()), "long_entry")
    ex = FakeLive(positions={"BTCUSDT": {"id": "p0", "symbol": "BTCUSDT", "order_type": "LONG", "status": "OPEN"}},
                  leverage={"leverage": "2", "margin_type": "ISOLATED"})
    bot, store = started_bot(df, ex, dry_run=False)
    bot.tick(now_after(df))
    assert not [c for c in ex.calls if c[0] == "order"]
    assert any("no duplicate" in e["message"] for e in store.load()["events"])


def test_opposite_crossover_closes_the_position():
    df = cut_at_last(candles(uptrend_with_pullbacks()), "cross_down")
    ex = FakeLive(positions={"BTCUSDT": {"id": "p0", "symbol": "BTCUSDT", "order_type": "LONG", "status": "OPEN"}},
                  leverage={"leverage": "2", "margin_type": "ISOLATED"})
    bot, _ = started_bot(df, ex, dry_run=False)
    bot.tick(now_after(df))
    assert ("close", "BTCUSDT") in ex.calls
    assert not [c for c in ex.calls if c[0] == "order"], "no short: close is above EMA200"


def test_stopped_bot_does_nothing_and_stop_wins():
    df = cut_at_last(candles(uptrend_with_pullbacks()), "long_entry")
    ex = FakeLive()
    bot, store = started_bot(df, ex, dry_run=False)
    bot.stop()
    bot.tick(now_after(df))
    assert ex.calls == [] and store.load()["running"] is False


def test_dry_run_keeps_virtual_positions_and_simulates_the_stop():
    df = cut_at_last(candles(uptrend_with_pullbacks()), "long_entry")
    bot, store = started_bot(df, None, dry_run=True)
    bot._exchange = None
    bot.store = store
    st = store.load()
    ex = DryRunExchange(st.setdefault("paper", {}), CryptoConfig.from_dict(st["config"]), None)
    bot._exchange = ex
    bot.tick(now_after(df))
    pos = ex.position("BTCUSDT")
    assert pos and pos["order_type"] == "LONG" and pos["stoploss"]["price"]
    sl = float(pos["stoploss"]["price"])
    last = df["close"].iloc[-1]
    later = candles(np.r_[df["close"].to_numpy(), sl * 0.99, sl * 0.98])      # the next candles fall through the stop
    bot.fetch = lambda *a, **k: later
    bot.tick(now_after(later))
    assert ex.position("BTCUSDT") is None
    assert ex.paper["closed"][0]["reason"].startswith("Stop-loss") and ex.paper["closed"][0]["pnl"] < 0
    assert last > sl


def test_due_waits_for_two_seconds_after_the_close():
    bot = CryptoBot(StateStore(FakeRepos()))
    st = {"running": True, "config": CryptoConfig(strategy="ema", timeframe="1h").to_dict(), "last_candle": {}}
    assert not bot.due(st, T0 + H + 1)                    # 1 s after the close: too early
    assert bot.due(st, T0 + H + 2)
    assert CryptoBot.next_wake(T0 + 10, H) == T0 + H + 2


def test_leverage_cap_and_validation():
    with pytest.raises(ValueError):
        CryptoConfig.from_dict({"strategy": "ema", "timeframe": "1h", "leverage": ccfg.MAX_LEVERAGE + 1})
    with pytest.raises(ValueError):
        CryptoConfig.from_dict({"strategy": "ema", "timeframe": "1h", "symbols": ["BTC-INR"]})
    with pytest.raises(ValueError):
        CryptoConfig.from_dict({"strategy": "ema", "timeframe": "1h", "max_margin_inr": ccfg.MAX_MARGIN_INR * 2})
    c = CryptoConfig.from_dict({"strategy": "ema", "timeframe": "1h", "symbols": "btc/usdt, ETHUSDT, ETHUSDT", "dry_run": "false"})
    assert c.symbols == ["BTCUSDT", "ETHUSDT"] and c.dry_run is False and c.margin_type == "ISOLATED"


# ─────────────────────────────────────────────────────────────── order idempotency (real LiveExchange, fake SDK)
class FakeSDK:
    def __init__(self, fail):
        self.fail, self.sent = fail, 0

    def place_order(self, symbol, **payload):
        self.sent += 1
        raise self.fail

    def get_order_detail(self, client_order_id=None, **k):
        return {"order_id": "found", "client_order_id": client_order_id}


@pytest.mark.parametrize("make", [
    lambda m: m.MudrexRequestError("read timeout"),
    lambda m: m.MudrexAPIError("duplicate", code=409),
])
def test_lost_or_duplicate_order_is_looked_up_not_resent(make, monkeypatch):
    import mudrex

    monkeypatch.setattr("time.sleep", lambda s: None)
    ex = LiveExchange.__new__(LiveExchange)
    ex.c = FakeSDK(make(mudrex))
    res = ex.place_order("BTCUSDT", {"client_order_id": "e921-x", "quantity": "0.01", "order_type": "LONG",
                                     "trigger_type": "MARKET", "is_stoploss": True, "stoploss_price": "1"})
    assert res["order_id"] == "found" and ex.c.sent == 1


# ─────────────────────────────────────────────────────────────── secret + API
def test_secret_is_stored_encrypted(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "app.sqlite3"))
    repos = FakeRepos()
    SecretStore(repos).save("my-super-secret-value-123")
    raw = repos.kv.get(SecretStore.KV_KEY)[0]
    assert "my-super-secret" not in raw
    assert SecretStore(repos).read() == "my-super-secret-value-123"
    assert ccfg.api_secret(repos) == ("my-super-secret-value-123", "app")


def test_api_status_connect_and_dry_run_start(client, monkeypatch, tmp_path):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "x.sqlite3"))
    df = cut_at_last(candles(uptrend_with_pullbacks()), "long_entry")
    monkeypatch.setattr("app.services.crypto.fetch_klines", lambda *a, **k: df)
    monkeypatch.setattr("app.services.crypto.closed_only", lambda d, *a, **k: d)
    s = client.get("/api/crypto").json()
    assert s["connection"]["connected"] is False and s["bot"]["running"] is None
    assert s["config"]["dry_run"] is True and s["config"]["caps"]["max_leverage"] == ccfg.MAX_LEVERAGE
    assert client.post("/api/crypto/connect", json={"api_secret": "x"}).status_code == 422

    assert client.post("/api/crypto/bot/start", json={"confirm_token": "nope"}).status_code == 422
    live = client.post("/api/crypto/bot/preview", json={"symbols": ["BTCUSDT"], "dry_run": False}).json()
    assert "Mudrex connected" in live["blocked_by"] and "confirm_token" not in live, "live needs a connected account"
    pv = client.post("/api/crypto/bot/preview", json={"symbols": ["BTCUSDT"], "dry_run": True}).json()
    assert pv["mode"] == "dry_run" and not pv["blocked_by"] and pv["confirm_token"]
    st = client.post("/api/crypto/bot/start", json={"confirm_token": pv["confirm_token"]}).json()
    assert st["bot"]["running"] is True and st["bot"]["mode"] == "dry_run"
    assert client.post("/api/crypto/bot/start", json={"confirm_token": pv["confirm_token"]}).status_code == 422, "one-time token"
    st = client.post("/api/crypto/bot/stop", json={"close_all": True}).json()
    assert st["bot"]["running"] is False
    assert json.dumps(st).find("api_secret") == -1


def test_api_requires_sign_in(anon):
    assert anon.get("/api/crypto").status_code == 401


# ─────────────────────────────────────────────────────────────── Mudrex error codes / positions / connection
class _Resp:
    def __init__(self, status):
        self.status_code = status


def test_http_status_not_mudrex_error_code():
    import mudrex

    from crypto.backtester import _retryable, http_status

    e = mudrex.MudrexAPIError("too many", code="RATE_LIMIT", response=_Resp(429), retry_after=3)
    assert http_status(e) == 429 and _retryable(e) == (True, 3.0)
    e = mudrex.MudrexAPIError("bad qty", code=429, response=_Resp(400))   # Mudrex code 429, HTTP 400: not a rate limit
    assert http_status(e) == 400 and _retryable(e)[0] is False


def test_duplicate_detected_by_http_409_even_with_other_mudrex_code(monkeypatch):
    import mudrex

    monkeypatch.setattr("time.sleep", lambda s: None)
    ex = LiveExchange.__new__(LiveExchange)
    ex.c = FakeSDK(mudrex.MudrexAPIError("client order id exists", code=1042, response=_Resp(409)))
    assert ex.place_order("BTCUSDT", {"client_order_id": "e921-y"})["order_id"] == "found" and ex.c.sent == 1


def test_any_listed_position_counts_as_open():
    ex = LiveExchange.__new__(LiveExchange)
    ex.c = type("C", (), {"get_positions": lambda self, limit=50: [{"id": "p", "symbol": "btcusdt", "order_type": "LONG"}]})()
    assert ex.position("BTCUSDT")["id"] == "p", "no 'status' field must not hide a position (would double up)"


def test_connection_check_and_connect(client, monkeypatch, tmp_path):
    import mudrex

    from app.services import crypto as svc

    monkeypatch.setenv("DB_PATH", str(tmp_path / "c.sqlite3"))
    good = "a" * 32
    calls = []

    class FakeClient:
        def __init__(self, api_secret=None, trade_currency="USDT", **k):
            calls.append(api_secret)
            if api_secret != good:
                raise mudrex.MudrexAPIError("invalid api secret", code="AUTH", response=_Resp(401))

        def get_available_funds(self):
            return {"balance": "1234.5"}

        def get_positions(self, limit=50):
            return []

    monkeypatch.setattr(mudrex, "TradeClient", FakeClient)
    svc._account_cache.clear()
    assert client.get("/api/crypto/connection").json()["connected"] is False
    bad = client.post("/api/crypto/connect", json={"api_secret": "b" * 32})
    assert bad.status_code == 422 and "refused" in bad.json()["detail"]
    ok = client.post("/api/crypto/connect", json={"api_secret": good}).json()
    assert ok["connected"] and ok["ok"] and ok["balance"] == 1234.5 and ok["hint"].endswith("aaaa")
    assert good not in json.dumps(ok)
    assert client.get("/api/crypto/connection?check=true").json()["balance"] == 1234.5
    assert client.delete("/api/crypto/connect").json()["connected"] is False


def test_spot_balance_and_inr_transfer(client, monkeypatch, tmp_path):
    import mudrex

    from app.services import crypto as svc

    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.sqlite3"))
    wallets = {"SPOT": 5000.0, "FUTURES": 0.0}
    posted = []

    class FakeClient:
        def __init__(self, api_secret=None, trade_currency="USDT", **k):
            assert trade_currency == "INR"

        def get_available_funds(self):
            return {"balance": str(wallets["FUTURES"]), "locked_amount": "0", "first_time_user": True}

        def get_wallet_funds(self):
            return {"total": wallets["SPOT"], "withdrawable": wallets["SPOT"]}

        def get_positions(self, limit=50):
            return []

        def _post(self, path, params=None, body=None, version="v1"):
            posted.append((path, body))
            amt = float(body["amount"])
            wallets[body["from_wallet_type"]] -= amt
            wallets[body["to_wallet_type"]] += amt
            return {"id": "tx-1"}

    monkeypatch.setattr(mudrex, "TradeClient", FakeClient)
    svc._account_cache.clear()
    assert client.post("/api/crypto/connect", json={"api_secret": "s" * 32}).status_code == 200
    c = client.get("/api/crypto/connection?check=true").json()
    assert c["balance"] == 0 and c["spot"] == {"total": 5000.0, "withdrawable": 5000.0}

    too_much = client.post("/api/crypto/transfer", json={"amount": 6000, "direction": "to_futures"})
    assert too_much.status_code == 422 and "5,000.00" in too_much.json()["detail"] and not posted
    ok = client.post("/api/crypto/transfer", json={"amount": "2500", "direction": "to_futures"}).json()
    assert posted == [("/futures/transfers/inr", {"amount": "2500.00", "from_wallet_type": "SPOT", "to_wallet_type": "FUTURES"})]
    assert ok["transfer"]["id"] == "tx-1" and ok["balance"] == 2500.0 and ok["spot"]["withdrawable"] == 2500.0
    assert client.post("/api/crypto/transfer", json={"amount": 0, "direction": "to_futures"}).status_code == 422
    assert client.post("/api/crypto/transfer", json={"amount": 10, "direction": "sideways"}).status_code == 422


def test_spot_style_is_long_only_at_1x():
    import numpy as np
    import pandas as pd

    from crypto.backtester import add_indicators
    from crypto.config import CryptoConfig

    cfg = CryptoConfig.from_dict({"strategy": "ema", "timeframe": "1h", "style": "spot", "leverage": 3})
    assert cfg.spot and cfg.leverage == 1
    n = 800
    t = np.arange(n)
    close = np.where(t < 400, 100 + t * 0.5, 300 - (t - 400) * 0.5) + 25 * np.sin(t / 12)   # up then down, with swings
    df = pd.DataFrame({"time": pd.date_range("2026-01-01", periods=n, freq="h", tz="UTC"), "open": close, "high": close + 1,
                       "low": close - 1, "close": close, "volume": 1.0})
    fut = add_indicators(df, CryptoConfig.from_dict({"strategy": "ema", "timeframe": "1h", }))
    spot = add_indicators(df, cfg)
    assert fut["short_entry"].any() and not spot["short_entry"].any()
    assert (spot["long_entry"] == fut["long_entry"]).all()
    with pytest.raises(ValueError):
        CryptoConfig.from_dict({"strategy": "ema", "timeframe": "1h", "style": "margin"})


def test_coin_style_stop_band_and_funding_cost():
    from crypto.config import CryptoConfig

    spot, fut = CryptoConfig.from_dict({"strategy": "ema", "timeframe": "1h", "style": "spot"}), CryptoConfig.from_dict({"strategy": "ema", "timeframe": "1h", })
    assert spot.stop_distance(100, 0.2) == 1.5            # 2×ATR = 0.4 % → widened to 1.5 %
    assert spot.stop_distance(100, 5) == 3.0              # 2×ATR = 10 % → capped at 3 %
    assert spot.stop_distance(100, 1) == 2.0              # inside the band: plain 2×ATR
    assert fut.stop_distance(100, 5) == 10.0              # futures unchanged
    assert spot.funding_rate_8h_pct > 0 and spot.timeframe in ("1h", "4h")


def test_check_pasted_coins(client, monkeypatch):
    from app.services import crypto as svc
    from crypto.backtester import KlineError

    listed = {"BTCUSDT", "ETHUSDT", "1000PEPEUSDT", "POLUSDT"}

    def fake(sym, *a, **k):
        import pandas as pd
        if sym not in listed:
            raise KlineError("No candles")
        return pd.DataFrame({"close": [1.0]})

    monkeypatch.setattr(svc, "fetch_klines", fake)
    svc._coin_cache.clear()
    r = client.post("/api/crypto/coins/check", json={"text": "btc, ETH  ,eth; usdt, PEPE, MATIC, SHIB, ETHUSDT"}).json()
    assert r["valid"] == ["BTCUSDT", "ETHUSDT", "1000PEPEUSDT", "POLUSDT"]
    assert {s["coin"] for s in r["skipped"]} == {"USDT", "SHIB"}
    assert {x["coin"]: x["as"] for x in r["renamed"]} == {"PEPE": "1000PEPEUSDT", "MATIC": "POLUSDT"}


def test_bot_caps_open_positions():
    from crypto.config import CryptoConfig

    cfg = CryptoConfig.from_dict({"strategy": "ema", "timeframe": "1h", "symbols": [f"C{i}USDT" for i in range(60)], "max_open_positions": 3})
    assert len(cfg.symbols) == 60 and cfg.max_open_positions == 3
    with pytest.raises(ValueError):
        CryptoConfig.from_dict({"strategy": "ema", "timeframe": "1h", "symbols": [f"C{i}USDT" for i in range(101)]})


def test_built_timeframes_from_minute_candles(monkeypatch):
    import numpy as np
    import pandas as pd

    from crypto import backtester as bt

    calls = []

    def fake_native(symbol, aggregation, bar_seconds, start, end, session=None):
        calls.append((aggregation, start, end))
        ts = np.arange(start // 60 * 60, end + 1, 60)
        px = 100 + (ts - ts[0]) / 60.0
        return pd.DataFrame({"time": pd.to_datetime(ts, unit="s", utc=True), "open": px, "high": px + 0.5, "low": px - 0.5,
                             "close": px + 0.25, "volume": 1.0, "ts": ts})

    monkeypatch.setattr(bt, "_fetch_native", fake_native)
    bt._M1.clear()
    t0 = 1_797_000_000 // 900 * 900
    df = bt.fetch_klines("BTCUSDT", "15m", 900, t0, t0 + 3600 - 60)
    assert list(df["ts"]) == [t0, t0 + 900, t0 + 1800, t0 + 2700]
    first = df.iloc[0]
    assert first["open"] == 100 and first["close"] == 114.25 and first["high"] == 114.5 and first["low"] == 99.5
    assert first["volume"] == 15
    # second call: the closed minutes come from memory, only newer ones are downloaded
    calls.clear()
    bt.fetch_klines("BTCUSDT", "15m", 900, t0, t0 + 7200 - 60)
    assert calls and calls[0][1] == t0 + 3600
    # every app timeframe validates; 15m backtests are capped
    from crypto.config import TIMEFRAMES, CryptoConfig
    for tf in ("5m", "10m", "15m", "20m", "30m", "45m", "1h", "2h", "3h", "4h"):
        assert tf in TIMEFRAMES and CryptoConfig.from_dict({"strategy": "ema", "timeframe": "1h", "timeframe": tf}).timeframe == tf


def test_minute_backtest_limits(client):
    r = client.post("/api/crypto/backtest", json={"timeframe": "5m", "symbols": [f"C{i}USDT" for i in range(6)]})
    assert r.status_code == 422 and "at most 5 coins" in r.json()["detail"]


# ─────────────────────────────────────────────────────────────── strategies: donchian / supertrend / momentum
def _trend_then_drop():
    x = np.arange(900)
    return np.where(x < 600, 100 + x * 0.3 + 3 * np.sin(x / 7), 280 - (x - 600) * 0.35 + 3 * np.sin(x / 7))


def test_every_strategy_trades_and_never_looks_ahead():
    df = candles(_trend_then_drop())
    for strat in ("donchian", "supertrend", "momentum"):
        cfg = CryptoConfig.from_dict({"strategy": strat, "timeframe": "1h"})
        full = add_indicators(df, cfg)
        for i in (400, 650, 800):                    # a row never changes when later candles arrive
            part = add_indicators(df.iloc[: i + 1], cfg)
            for col in ("long_entry", "short_entry", "cross_up", "cross_down"):
                assert part[col].iloc[-1] == full[col].iloc[i], (strat, col, i)
        if strat == "supertrend":                    # flips with the line; entries also need the 200 EMA to agree
            assert full["cross_up"].any() and full["cross_down"].any()
            continue
        assert backtest(df, cfg, 10_000)["metrics"]["total_trades"] > 0, strat


def test_donchian_needs_a_breakout_and_a_trend():
    x = np.concatenate([np.full(300, 100.0), np.linspace(100, 160, 150)])
    d = add_indicators(candles(x + np.sin(np.arange(len(x))) * 0.2), CryptoConfig.from_dict({"strategy": "donchian", "timeframe": "1h"}))
    assert not d["long_entry"].iloc[:300].any(), "a flat market gives no breakout entry"
    assert d["long_entry"].iloc[300:].any()


def test_strategy_settings_are_validated_and_default_to_the_tested_ones():
    c = CryptoConfig.from_dict({})
    assert (c.strategy, c.timeframe, c.risk_per_trade_pct) == ("donchian", "4h", 0.5)
    with pytest.raises(ValueError):
        CryptoConfig.from_dict({"strategy": "martingale"})
    with pytest.raises(ValueError):
        CryptoConfig.from_dict({"channel_entry": 2})


def test_a_bot_saved_before_strategies_existed_keeps_its_ema_rule(repos):
    import json as _json

    from crypto.bot import STATE_KEY, StateStore

    repos.kv.set(STATE_KEY, _json.dumps({"running": True, "config": {"symbols": ["BTCUSDT"], "timeframe": "1h"}}))
    cfg = CryptoConfig.from_dict(StateStore(repos).load()["config"])
    assert cfg.strategy == "ema" and cfg.timeframe == "1h"


def test_backtest_endpoint_works_for_every_strategy_and_caches(client, monkeypatch):
    """Regression: the cache key held a list, so every crypto backtest was a 500 (the browser says "Failed to fetch")."""
    from app.services import crypto as svc

    calls = []

    def fake(cfg, days, end):
        calls.append(cfg.strategy)
        df = candles(_trend_then_drop())
        res = backtest(df, cfg, 10_000)
        res["from"], res["to"] = df["time"].iloc[0].isoformat(), df["time"].iloc[-1].isoformat()
        return {s: res for s in cfg.symbols}
    monkeypatch.setattr(svc, "run_backtest", fake)
    for strat in ("donchian", "supertrend", "momentum", "ema"):
        r = client.post("/api/crypto/backtest", json={"strategy": strat, "symbols": ["BTCUSDT", "ETHUSDT"], "timeframe": "1h", "days": 365})
        assert r.status_code == 200, (strat, r.text)
        assert set(r.json()["symbols"]) == {"BTCUSDT", "ETHUSDT"}
    client.post("/api/crypto/backtest", json={"strategy": "ema", "symbols": ["BTCUSDT", "ETHUSDT"], "timeframe": "1h", "days": 365})
    assert calls == ["donchian", "supertrend", "momentum", "ema"], "the repeat was served from the cache"


# ─────────────────────────────────────────────────────────────── several bots at once (one per strategy)
def _start(client, strategy, **extra):
    pv = client.post("/api/crypto/bot/preview", json={"strategy": strategy, "dry_run": True, "symbols": ["BTCUSDT"], "timeframe": "1h", **extra})
    assert pv.status_code == 200, pv.text
    return pv.json()


def test_two_strategies_run_side_by_side_but_not_the_same_strategy_twice(client, monkeypatch):
    from app.services import crypto as svc

    monkeypatch.setattr(svc, "fetch_klines", lambda *a, **k: candles(_trend_then_drop()))
    for strat in ("donchian", "supertrend"):
        pv = _start(client, strat)
        assert pv["blocked_by"] == [], pv["blocked_by"]
        r = client.post("/api/crypto/bot/start", json={"confirm_token": pv["confirm_token"]})
        assert r.status_code == 200, r.text
    bots = {b["id"]: b for b in client.get("/api/crypto").json()["bots"]}
    assert bots["donchian"]["running"] and bots["supertrend"]["running"] and not bots["momentum"]["running"]
    assert "Not already running" in _start(client, "donchian")["blocked_by"]
    one = client.get("/api/crypto?bot=supertrend").json()
    assert one["selected"] == "supertrend" and one["config"]["strategy"] == "supertrend" and one["bot"]["running"]
    assert client.post("/api/crypto/bot/stop", json={"bot": "donchian"}).status_code == 200
    bots = {b["id"]: b for b in client.get("/api/crypto").json()["bots"]}
    assert not bots["donchian"]["running"] and bots["supertrend"]["running"], "stopping one leaves the other running"
    assert client.get("/api/crypto/connection").json()["bot"]["running"] is True


def test_two_live_bots_cannot_share_a_coin(client, repos):
    from crypto.bot import StateStore

    StateStore(repos, "donchian").update(lambda st: st.update(running=True, mode="live", config={"strategy": "donchian", "symbols": ["BTCUSDT"], "timeframe": "4h"}))
    pv = client.post("/api/crypto/bot/preview", json={"strategy": "momentum", "dry_run": False, "symbols": ["BTCUSDT", "ETHUSDT"], "timeframe": "4h"}).json()
    assert "Coins not used by another live bot" in pv["blocked_by"]
