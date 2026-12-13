"""Scanning a whole list: one row per stock, a failing stock doesn't sink the rest, nothing is saved."""
from __future__ import annotations

import pytest

from app.errors import Unprocessable
from app.services.ema import EmaService
from tests.test_ema import intraday


def svc(monkeypatch) -> EmaService:
    s = EmaService(None, None)  # type: ignore[arg-type]

    def candles(st, start, end):
        if st.instrument_key == "BAD":
            raise Unprocessable("no candles")
        return intraday(days=120, minutes=15, seed=len(st.instrument_key))

    monkeypatch.setattr(s, "_candles", candles)
    return s


STOCKS = [{"key": "NSE_EQ|A", "symbol": "A"}, {"key": "BAD", "symbol": "BAD"}, {"key": "NSE_EQ|CC", "symbol": "CC"}]


def test_signal_scan(monkeypatch):
    out = svc(monkeypatch).scan({"kind": "signal", "settings": {"timeframe": "15m"}, "stocks": STOCKS})
    assert [r["symbol"] for r in out["rows"]] == ["A", "BAD", "CC"]
    assert out["failed"] == 1 and "error" in out["rows"][1]
    assert out["rows"][0]["action"]


def test_backtest_scan_totals(monkeypatch):
    out = svc(monkeypatch).scan({"kind": "backtest", "settings": {"timeframe": "15m", "backtest_start": "2020-01-01", "backtest_end": "2100-01-01"}, "stocks": STOCKS})
    ok = [r for r in out["rows"] if "error" not in r]
    assert out["totals"]["stocks"] == len(ok) == 2
    assert out["totals"]["net_pnl"] == pytest.approx(sum(r["net_pnl"] for r in ok), abs=0.01)


def test_scan_rejects_empty_and_huge(monkeypatch):
    s = svc(monkeypatch)
    with pytest.raises(Unprocessable):
        s.scan({"kind": "signal", "stocks": []})
    with pytest.raises(Unprocessable):
        s.scan({"kind": "signal", "stocks": [{"key": str(i)} for i in range(151)]})


class Kv:
    def __init__(self): self.d = {}
    def get(self, k): return self.d.get(k), None
    def set(self, k, v): self.d[k] = v


def test_saved_configs():
    from types import SimpleNamespace
    s = EmaService(None, SimpleNamespace(kv=Kv()))  # type: ignore[arg-type]
    assert s.configs() == []
    s.save_config({"name": "A", "settings": {"fast": 5, "slow": 13}, "stocks": [{"key": "k1", "symbol": "S1"}], "results": {"net_pnl": 5}})
    items = s.save_config({"name": "A", "settings": {"fast": 9, "slow": 21}})   # same name replaces
    assert len(items) == 1 and items[0]["settings"]["fast"] == 9 and items[0]["stocks"]
    items = s.save_config({"name": "B", "settings": {}})
    assert [c["name"] for c in items] == ["B", "A"]
    assert [c["name"] for c in s.delete_config(items[0]["id"])] == ["A"]
    with pytest.raises(Unprocessable):
        s.save_config({"name": " ", "settings": {}})


def test_cancel_backtest(monkeypatch):
    s = svc(monkeypatch)
    assert s.cancel_backtest() == {"cancelled": False}   # nothing running: nothing to do
    orig = s._candles

    def slow(st, a, b):
        s.cancel_backtest()   # the user presses Cancel while the first stock is loading
        return orig(st, a, b)

    monkeypatch.setattr(s, "_candles", slow)
    from app.errors import BadRequest
    with pytest.raises(BadRequest):
        s.scan({"kind": "backtest", "settings": {"timeframe": "15m", "backtest_start": "2020-01-01", "backtest_end": "2100-01-01"}, "stocks": STOCKS})
    assert not s._lock.locked()   # the lock is free again, a new backtest can start
    monkeypatch.setattr(s, "_candles", orig)
    assert s.scan({"kind": "backtest", "settings": {"timeframe": "15m", "backtest_start": "2020-01-01", "backtest_end": "2100-01-01"}, "stocks": STOCKS})["rows"]
