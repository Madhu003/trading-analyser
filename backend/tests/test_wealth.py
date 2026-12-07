"""Family wealth dashboard: entries per person × type, totals, Upstox holdings in one person's equity."""
from __future__ import annotations

import pytest

from app.errors import NotFound, Unprocessable
from app.services import wealth as wealth_mod
from app.services.wealth import WealthService
from screener.settings import Settings


@pytest.fixture
def svc(repos):
    return WealthService(Settings.load(), repos)


def test_defaults_are_madhu_and_meena(svc):
    d = svc.dashboard(live=False)
    assert d["people"] == ["Madhu", "Meena"] and d["upstox_owner"] == "Madhu"
    assert d["overall"]["total"] == 0 and set(d["by_person"]) == {"Madhu", "Meena"}
    assert d["categories"] == {"equity": "Equity", "debt": "Debt", "mf": "Mutual funds"}


def test_totals_per_person_type_and_overall(svc):
    svc.add({"owner": "Madhu", "category": "equity", "name": "Zerodha demat", "value": 100000, "invested": 80000})
    svc.add({"owner": "Madhu", "category": "debt", "name": "PPF", "value": 50000})
    svc.add({"owner": "Meena", "category": "mf", "name": "Parag Parikh Flexi Cap", "value": 30000, "invested": 25000})
    d = svc.add({"owner": "Meena", "category": "debt", "name": "SBI FD", "value": "20000"})
    m, e = d["by_person"]["Madhu"], d["by_person"]["Meena"]
    assert (m["equity"], m["debt"], m["mf"], m["total"]) == (100000, 50000, 0, 150000)
    assert (e["equity"], e["debt"], e["mf"], e["total"]) == (0, 20000, 30000, 50000)
    assert d["overall"] == {"equity": 100000, "debt": 70000, "mf": 30000, "total": 200000,
                            "invested": 80000 + 50000 + 25000 + 20000}   # value counts as invested when not given


def test_upstox_holdings_add_to_the_owners_equity(svc, monkeypatch):
    monkeypatch.setattr(wealth_mod.BrokerService, "holdings",
                        lambda self: [{"value": 12000, "invested": 10000}, {"value": 3000, "invested": 3500}])
    svc.add({"owner": "Madhu", "category": "equity", "name": "Other demat", "value": 5000})
    d = svc.dashboard()
    assert d["upstox"] == {"ok": True, "error": None, "count": 2, "value": 15000, "invested": 13500}
    assert d["by_person"]["Madhu"]["equity"] == 20000 and d["overall"]["total"] == 20000
    d = svc.save_settings({"upstox_owner": "Meena"})
    assert svc.dashboard()["by_person"]["Meena"]["equity"] == 15000
    svc.save_settings({"upstox_owner": None})
    assert svc.dashboard()["upstox"] is None and svc.dashboard()["overall"]["total"] == 5000


def test_upstox_not_connected_still_shows_the_rest(svc):
    svc.add({"owner": "Meena", "category": "mf", "name": "Index fund", "value": 1000})
    d = svc.dashboard()            # no Upstox token in tests
    assert d["upstox"]["ok"] is False and d["upstox"]["error"]
    assert d["overall"]["total"] == 1000


def test_edit_and_delete(svc):
    d = svc.add({"owner": "Madhu", "category": "mf", "name": "ELSS", "value": 1000})
    item = d["items"][0]
    d = svc.update(item["id"], {**item, "value": 1500, "category": "equity"})
    assert d["by_person"]["Madhu"]["equity"] == 1500 and d["by_person"]["Madhu"]["mf"] == 0
    assert svc.delete(item["id"])["overall"]["total"] == 0
    with pytest.raises(NotFound):
        svc.delete(item["id"])


@pytest.mark.parametrize("bad", [
    {"owner": "Ravi", "category": "equity", "name": "x", "value": 1},
    {"owner": "Madhu", "category": "gold", "name": "x", "value": 1},
    {"owner": "Madhu", "category": "debt", "name": " ", "value": 1},
    {"owner": "Madhu", "category": "debt", "name": "FD"},
    {"owner": "Madhu", "category": "debt", "name": "FD", "value": -5},
    {"owner": "Madhu", "category": "debt", "name": "FD", "value": "abc"},
])
def test_bad_entries_are_refused(svc, bad):
    with pytest.raises(Unprocessable):
        svc.add(bad)


def test_people_can_change_but_not_lose_entries(svc):
    svc.add({"owner": "Meena", "category": "debt", "name": "FD", "value": 1})
    with pytest.raises(Unprocessable, match="Meena still has 1 entry"):
        svc.save_settings({"people": ["Madhu"]})
    d = svc.save_settings({"people": ["Madhu", "Meena", " Mom "]})
    assert d["people"] == ["Madhu", "Meena", "Mom"] and "Mom" in d["by_person"]
    with pytest.raises(Unprocessable):
        svc.save_settings({"people": []})
    with pytest.raises(Unprocessable):
        svc.save_settings({"upstox_owner": "Nobody"})


def test_api(client):
    r = client.post("/api/wealth/items", json={"owner": "Madhu", "category": "debt", "name": "PPF", "value": 2500})
    assert r.status_code == 200 and r.json()["overall"]["debt"] == 2500
    assert client.post("/api/wealth/items", json={"owner": "X", "category": "debt", "name": "PPF", "value": 1}).status_code == 422
    d = client.get("/api/wealth").json()
    assert d["items"][0]["name"] == "PPF" and d["upstox"]["ok"] is False
    assert client.put("/api/wealth/settings", json={"people": ["Madhu", "Meena"], "upstox_owner": "Meena"}).json()["upstox_owner"] == "Meena"
    assert client.delete(f"/api/wealth/items/{d['items'][0]['id']}").json()["items"] == []


def test_needs_sign_in(anon):
    assert anon.get("/api/wealth").status_code == 401
