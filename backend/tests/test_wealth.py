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
    assert list(d["categories"]) == ["equity", "mf", "gold", "bonds", "bank", "debt"]
    assert d["upstox_categories"] == ["equity", "mf", "gold"]


def test_totals_per_person_type_and_overall(svc):
    svc.add({"owner": "Madhu", "category": "bank", "name": "HDFC savings", "value": 100000})
    svc.add({"owner": "Madhu", "category": "bonds", "name": "Tata Capital NCD", "value": 50000, "invested": 48000})
    svc.add({"owner": "Meena", "category": "mf", "name": "Parag Parikh Flexi Cap", "value": 30000, "invested": 25000})
    d = svc.add({"owner": "Meena", "category": "gold", "name": "SGB 2028", "value": "20000"})
    m, e = d["by_person"]["Madhu"], d["by_person"]["Meena"]
    assert (m["bank"], m["bonds"], m["total"]) == (100000, 50000, 150000)
    assert (e["mf"], e["gold"], e["total"]) == (30000, 20000, 50000)
    assert d["overall"]["total"] == 200000 and d["overall"]["equity"] == 0
    assert d["overall"]["invested"] == 100000 + 48000 + 25000 + 20000   # value counts as invested when not given


HOLDINGS = [{"symbol": "TCS", "name": "Tata Consultancy", "qty": 3, "value": 12000, "invested": 10000},
            {"symbol": "SGBAUG28V-GB", "name": "Sovereign Gold Bond 2028", "qty": 2, "value": 15000, "invested": 9000},
            {"symbol": "GOLDBEES", "name": "Nippon India ETF Gold BeES", "qty": 10, "value": 700, "invested": 600},
            {"symbol": "INFY", "name": "Infosys", "qty": 1, "value": 3000, "invested": 3500}]
FUNDS = [{"name": "Parag Parikh Flexi Cap", "folio": "123", "qty": 100, "value": 8000, "invested": 6000}]


def test_upstox_fills_madhus_equity_mf_and_gold(svc, monkeypatch):
    monkeypatch.setattr(wealth_mod.BrokerService, "holdings", lambda self: HOLDINGS)
    monkeypatch.setattr(wealth_mod.BrokerService, "mf_holdings", lambda self: FUNDS)
    svc.add({"owner": "Madhu", "category": "bank", "name": "SBI savings", "value": 5000})
    d = svc.dashboard()
    parts = d["upstox"]["parts"]
    assert (parts["equity"]["value"], parts["equity"]["count"]) == (15000, 2)
    assert (parts["gold"]["value"], parts["gold"]["count"]) == (15700, 2)
    assert (parts["mf"]["value"], parts["mf"]["items"][0]["detail"]) == (8000, "folio 123")
    m = d["by_person"]["Madhu"]
    assert (m["equity"], m["gold"], m["mf"], m["bank"], m["total"]) == (15000, 15700, 8000, 5000, 43700)
    assert d["by_person"]["Meena"]["total"] == 0           # Meena: only what is typed in
    svc.save_settings({"upstox_owner": "Meena"})
    assert svc.dashboard()["by_person"]["Meena"]["total"] == 38700
    svc.save_settings({"upstox_owner": None})
    assert svc.dashboard()["upstox"] is None and svc.dashboard()["overall"]["total"] == 5000


def test_mutual_funds_failing_keeps_the_demat_part(svc, monkeypatch):
    monkeypatch.setattr(wealth_mod.BrokerService, "holdings", lambda self: HOLDINGS[:1])
    def no_mf(self):
        raise wealth_mod.AppError("MF not enabled")
    monkeypatch.setattr(wealth_mod.BrokerService, "mf_holdings", no_mf)
    d = svc.dashboard()
    assert d["upstox"]["parts"]["mf"] == {**d["upstox"]["parts"]["mf"], "ok": False, "error": "MF not enabled"}
    assert d["by_person"]["Madhu"]["equity"] == 12000 and d["by_person"]["Madhu"]["mf"] == 0


def test_gold_detection():
    assert wealth_mod.is_gold({"symbol": "SGBJAN29X-GB", "name": "SGB"})
    assert wealth_mod.is_gold({"symbol": "X", "name": "2.50% Sovereign Gold Bonds"})
    assert wealth_mod.is_gold({"symbol": "GOLDBEES", "name": "Gold BeES"})
    assert not wealth_mod.is_gold({"symbol": "GOLDIAM", "name": "Goldiam International"})


def test_upstox_not_connected_still_shows_the_rest(svc):
    svc.add({"owner": "Meena", "category": "mf", "name": "Index fund", "value": 1000})
    d = svc.dashboard()            # no Upstox token in tests
    assert d["upstox"]["ok"] is False and d["upstox"]["error"]
    assert d["overall"]["total"] == 1000


def test_edit_and_delete(svc):
    d = svc.add({"owner": "Madhu", "category": "mf", "name": "ELSS", "value": 1000})
    item = d["items"][0]
    d = svc.update(item["id"], {**item, "value": 1500, "category": "bank"})
    assert d["by_person"]["Madhu"]["bank"] == 1500 and d["by_person"]["Madhu"]["mf"] == 0
    assert svc.delete(item["id"])["overall"]["total"] == 0
    with pytest.raises(NotFound):
        svc.delete(item["id"])


@pytest.mark.parametrize("bad", [
    {"owner": "Ravi", "category": "equity", "name": "x", "value": 1},
    {"owner": "Madhu", "category": "crypto", "name": "x", "value": 1},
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
