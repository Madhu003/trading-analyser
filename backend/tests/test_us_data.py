from __future__ import annotations

from datetime import datetime

import pytest

from us import data
from us.data import DataError


def js(ts, o=None, h=None, l=None, c=None, v=None, price=None):
    n = len(ts)
    f = lambda x, d: x if x is not None else [d] * n
    res = {"timestamp": ts, "indicators": {"quote": [{"open": f(o, 10.0), "high": f(h, 11.0), "low": f(l, 9.0),
                                                       "close": f(c, 10.5), "volume": f(v, 100)}]}, "meta": {"regularMarketPrice": price}}
    return {"chart": {"result": [res], "error": None}}


# 2026-12-14 14:30 UTC = 09:30 ET (Monday)
T0 = 1797258600
DAY = 86400


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    data.clear_cache()
    monkeypatch.setattr(data, "_sleep", lambda s: None)
    monkeypatch.setattr(data, "_now", lambda: datetime(2026, 12, 15, 12, 0))
    yield
    data.clear_cache()


def test_parse_daily_basic():
    df = data.parse_chart(js([T0, T0 + DAY]))
    assert list(df.columns) == ["Time", "Open", "High", "Low", "Close", "Volume"]
    assert df["Time"].iloc[0] == datetime(2026, 12, 14) and df["Time"].dt.tz is None


def test_parse_intraday_is_eastern_wall_clock():
    df = data.parse_chart(js([T0]), daily=False)
    assert df["Time"].iloc[0] == datetime(2026, 12, 14, 9, 30)


def test_parse_drops_nulls_and_bad_bars():
    ts = [T0 + i * DAY for i in range(6)]
    df = data.parse_chart(js(ts, o=[10, None, 10, 10, 10, 10], h=[11, 11, 11, 8, 11, 11], l=[9, 9, 9, 9, 9, 9],
                             c=[10, 10, 0, 10, 10.5, -1], v=[1, 1, 1, 1, 1, 1]))
    assert len(df) == 2       # null open, zero close, high<low, negative close dropped
    assert df["Time"].is_monotonic_increasing


def test_parse_sorts_and_dedupes():
    df = data.parse_chart(js([T0 + DAY, T0, T0]))
    assert len(df) == 2 and df["Time"].is_monotonic_increasing and df["Time"].is_unique


@pytest.mark.parametrize("bad", [{}, {"chart": {"result": None, "error": None}},
                                 {"chart": {"result": None, "error": {"description": "nope"}}},
                                 js([]), js([T0], c=[None])])
def test_parse_rejects(bad):
    with pytest.raises(DataError):
        data.parse_chart(bad)


def test_parse_quote():
    assert data.parse_quote(js([T0], price=12.5)) == 12.5
    for p in (None, 0, -1):
        with pytest.raises(DataError):
            data.parse_quote(js([T0], price=p))


def test_stale_daily_raises():
    old = js([T0 - 10 * DAY])
    data._get = lambda url, params: old
    with pytest.raises(DataError, match="stale"):
        data.fetch_daily("AAPL")


def test_daily_ok_and_health(monkeypatch):
    monkeypatch.setattr(data, "_get", lambda u, p: js([T0 - DAY, T0]))
    assert len(data.fetch_daily("aapl")) == 2
    assert data.data_health()["ok"] is True


def test_intraday_max_age(monkeypatch):
    monkeypatch.setattr(data, "_get", lambda u, p: js([T0]))          # bar 09:30, "now" 12:00
    assert len(data.fetch_intraday("AAPL")) == 1                       # no max_age: allowed
    with pytest.raises(DataError, match="stale"):
        data.fetch_intraday("AAPL", max_age=20)


def test_cache_ttl(monkeypatch):
    calls, clock = [], [0.0]
    monkeypatch.setattr(data, "_mono", lambda: clock[0])
    monkeypatch.setattr(data, "_get", lambda u, p: calls.append(1) or js([T0], price=5.0))
    assert data.quote("AAPL") == 5.0 and data.quote("AAPL") == 5.0
    assert len(calls) == 1
    clock[0] = 16
    data.quote("AAPL")
    assert len(calls) == 2
    data.fetch_intraday("AAPL"); clock[0] = 30; data.fetch_intraday("AAPL")
    assert len(calls) == 3          # intraday ttl 20s: second call (at +14s) cached
    clock[0] = 40; data.fetch_intraday("AAPL")
    assert len(calls) == 4


def test_retry_then_success_and_failure(monkeypatch):
    n = []

    def flaky(u, p):
        n.append(1)
        if len(n) < 3:
            raise data._Retry("HTTP 503")
        return js([T0], price=3.0)

    monkeypatch.setattr(data, "_get", flaky)
    assert data.quote("MSFT") == 3.0 and len(n) == 3
    data.clear_cache(); n.clear()
    monkeypatch.setattr(data, "_get", lambda u, p: (n.append(1), (_ for _ in ()).throw(data._Retry("HTTP 500")))[1])
    with pytest.raises(DataError):
        data.quote("MSFT")
    assert len(n) == 3 and data.data_health()["ok"] is False and "500" in data.data_health()["last_error"]


def test_http_404_not_retried(monkeypatch):
    n = []
    monkeypatch.setattr(data, "_get", lambda u, p: (n.append(1), (_ for _ in ()).throw(DataError("HTTP 404")))[1])
    with pytest.raises(DataError):
        data.quote("ZZZZ")
    assert len(n) == 1


def test_bad_symbol_and_interval():
    for s in ("", "a b", "../x", "1ABC"):
        with pytest.raises(DataError):
            data.quote(s)
    with pytest.raises(DataError):
        data.fetch_intraday("AAPL", interval="3m")
