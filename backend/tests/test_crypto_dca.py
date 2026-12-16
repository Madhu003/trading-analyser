"""DCA: scheduled, capped, tracked buys (nothing is sent to an exchange)."""
from __future__ import annotations

from datetime import datetime

import pytest

from crypto.dca import Dca, clean
from screener.constants import IST

MONDAY_10 = datetime(2026, 12, 14, 10, 5, tzinfo=IST)


def make(repos, now, prices=None):
    return Dca(repos, price=lambda s: (prices or {"BTCUSDT": 50000.0, "ETHUSDT": 2500.0})[s], now=lambda: now)


def test_defaults_are_small_and_safe():
    c = clean(None)
    assert c["enabled"] is False and c["amount_inr"] == 500 and c["frequency"] == "weekly" and c["max_total_inr"] == 50_000


def test_buys_once_on_the_due_day_and_tracks_holdings(repos):
    d = make(repos, MONDAY_10)
    d.configure({"enabled": True})
    assert len(d.tick()) == 2 and d.tick() == [], "a second tick the same day buys nothing"
    h = d.status()["holdings"]
    assert h["invested"] == 1000 and {r["symbol"] for r in h["rows"]} == {"BTCUSDT", "ETHUSDT"}
    assert h["value"] is not None and abs(h["pnl"]) < 1e-6, "valued at the same price it was bought at"


def test_waits_for_the_right_weekday_and_hour(repos):
    tue = datetime(2026, 12, 15, 10, 5, tzinfo=IST)
    early = datetime(2026, 12, 14, 9, 0, tzinfo=IST)
    for now in (tue, early):
        d = make(repos, now); d.configure({"enabled": True})
        assert d.tick() == []
    off = make(repos, MONDAY_10); off.configure({"enabled": False})
    assert off.tick() == []


def test_total_cap_stops_buying(repos):
    d = make(repos, MONDAY_10)
    d.configure({"enabled": True, "amount_inr": 500, "max_total_inr": 700})
    made = d.tick()
    assert sum("skipped" in m for m in made) == 1 and d.status()["holdings"]["invested"] == 500


def test_validation(repos):
    for bad in ({"amount_inr": 5}, {"frequency": "hourly"}, {"symbols": "BTC"}, {"max_total_inr": 100, "amount_inr": 500}):
        with pytest.raises(ValueError):
            clean(bad)


def test_endpoints(client):
    r = client.get("/api/crypto/dca")
    assert r.status_code == 200 and r.json()["config"]["enabled"] is False
    assert client.post("/api/crypto/dca/config", json={"amount_inr": 1}).status_code == 422


def test_backtest_buys_on_schedule_and_compares_with_a_lump_sum(monkeypatch):
    import numpy as np
    import pandas as pd

    from crypto import backtester
    from crypto.dca import backtest

    end = int(datetime(2026, 12, 14, 12, tzinfo=IST).timestamp())
    ts = np.arange(end - 60 * 86400, end, 14400)
    px = np.linspace(100.0, 200.0, len(ts))                       # a steady rise
    df = pd.DataFrame({"ts": ts, "open": px, "high": px, "low": px, "close": px, "volume": 1.0})
    monkeypatch.setattr(backtester, "fetch_klines", lambda *a, **k: df)
    r = backtest(["BTCUSDT"], 60, 500, "weekly", 0, 10, end=end)["symbols"]["BTCUSDT"]
    assert 7 <= r["buys"] <= 9 and r["invested"] == 500 * r["buys"]
    assert r["pnl"] > 0 and r["lump_sum_pct"] > r["pnl_pct"], "in a steady rise, buying everything on day one wins"
