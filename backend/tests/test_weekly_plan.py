"""52-week weekly automated plan: confirm once, buys fresh breakouts weekly, fixed paper/live mode."""
from datetime import datetime

import pytest

from screener.constants import ORDER_MODE_LIVE, ORDER_MODE_PAPER, ToolStatus
from screener.orders import OrderError
from screener.paper import TradingMode
from screener.settings import Settings
from screener.weekly_pilot import WeeklyPilot

IST_MON_10 = datetime(2026, 12, 14, 10, 0)
SIGNALS = [{"symbol": "AXISBANK", "price": 1000.0, "fresh_breakout": True, "pct_vs_52w_high": 1},
           {"symbol": "KOTAKBANK", "price": 500.0, "fresh_breakout": False},
           {"symbol": "TCS", "price": 2400.0, "fresh_breakout": True, "pct_vs_52w_high": 0.5},
           {"symbol": "MRF", "price": 120000.0, "fresh_breakout": True, "pct_vs_52w_high": 2}]


class FakeTool:
    def __init__(self, repos): self.repos = repos
    def active(self): return [p for p in self.repos.tool_positions.all(ORDER_MODE_PAPER) if p["status"] == ToolStatus.OPEN]


class FakeOrders:
    """Stands in for OrderService: records orders and opens paper tool positions."""

    def __init__(self, repos):
        self.repos, self.placed, self.tool, self._n = repos, [], FakeTool(repos), 0

    def preview(self, action, symbol, qty=None):
        self._n += 1
        return {"blocked_by": [], "confirm_token": (action, symbol, qty)}

    def place(self, token):
        action, symbol, qty = token
        self.placed.append(token)
        if action == "BUY":
            pid = self.repos.tool_positions.add({"symbol": symbol, "qty": qty, "plan_price": 1000.0, "fill_price": 1000.0,
                                                 "stop_loss": 700.0, "target": 1600.0, "status": ToolStatus.OPEN,
                                                 "mode": ORDER_MODE_PAPER, "created_at": "2026-12-14T10:00:00", "updated_at": "2026-12-14T10:00:00"})
            return {"tool_position_id": pid, "price": 1000.0}
        return {}


@pytest.fixture
def pilot(repos, monkeypatch):
    TradingMode.set(repos, ORDER_MODE_PAPER)
    p = WeeklyPilot(Settings.load({}), repos, orders=FakeOrders(repos))
    monkeypatch.setattr(p, "_scan", lambda: SIGNALS)
    monkeypatch.setattr(p, "_paper_exits", lambda plan: [])
    return p


def arm(p, **cfg):
    pv = p.preview({"budget": 20_000, "per_stock": 5_000, "max_stocks": 5, "max_loss": 5_000, **cfg})
    assert not pv["blocked_by"], pv["checks"]
    assert any("virtual paper money" in s for s in pv["summary"])
    return p.arm(pv["confirm_token"])


def test_confirm_once_then_buys_fresh_breakouts_once_a_week(pilot):
    st = arm(pilot)
    assert st["plan"]["mode"] == ORDER_MODE_PAPER and st["plan"]["status"] == "active"
    assert pilot.tick(datetime(2026, 12, 13, 10, 0)) == []          # Sunday: nothing
    assert pilot.tick(datetime(2026, 12, 14, 9, 20)) == []          # before 09:30
    done = pilot.tick(IST_MON_10)
    # fresh only, MRF skipped (one share > ₹5,000), KOTAK not fresh
    assert [t[1] for t in pilot.orders.placed] == ["AXISBANK", "TCS"]
    assert pilot.orders.placed[0][2] == 5 and pilot.orders.placed[1][2] == 2
    assert done == ["buy AXISBANK", "buy TCS"]
    assert pilot.tick(datetime(2026, 12, 15, 11, 0)) == []          # same week: no second scan
    assert len(pilot.orders.placed) == 2


def test_budget_and_max_stocks_cap_buys(pilot):
    arm(pilot, budget=5_000, max_stocks=5)
    pilot.tick(IST_MON_10)
    assert [t[1] for t in pilot.orders.placed] == ["AXISBANK"]


def test_mode_switch_pauses_instead_of_trading_other_mode(pilot, repos):
    arm(pilot)
    TradingMode.set(repos, ORDER_MODE_LIVE)
    p2 = WeeklyPilot(Settings.load({}), repos, orders=pilot.orders)
    assert p2.tick(IST_MON_10) == ["paused"] and not pilot.orders.placed
    assert p2.plan()["status"] == "paused"


def test_token_is_one_time_and_one_plan_at_a_time(pilot):
    pv = pilot.preview({"budget": 20_000, "per_stock": 5_000})
    pilot.arm(pv["confirm_token"])
    with pytest.raises(OrderError):
        pilot.arm(pv["confirm_token"])
    assert pilot.preview({})["blocked_by"] == ["No other plan running"]


def test_bad_values_are_blocked(pilot):
    assert "Plan values" in pilot.preview({"per_stock": 100, "budget": 50})["blocked_by"]


def test_stop_sells_what_it_bought(pilot):
    arm(pilot)
    pilot.tick(IST_MON_10)
    st = pilot.stop(sell_all=True)
    assert st["plan"]["status"] == "stopped"
    assert sorted(t[1] for t in pilot.orders.placed if t[0] == "SELL") == ["AXISBANK", "TCS"]


def test_api_requires_confirm_token(client):
    assert client.get("/api/weekly-plan").json()["plan"] is None
    assert client.post("/api/weekly-plan/arm", json={"confirm_token": "nope"}).status_code == 422
