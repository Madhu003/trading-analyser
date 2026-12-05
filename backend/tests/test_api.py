"""HTTP API: sign-in is enforced, every endpoint answers in the shape the web app expects."""
from __future__ import annotations

import pytest


def test_health_is_public(anon):
    assert anon.get("/api/health").json() == {"status": "ok"}


@pytest.mark.parametrize("path", ["/api/books", "/api/tracker", "/api/trading", "/api/storage/usage", "/api/settings",
                                  "/api/ema/options/positions", "/api/push", "/api/runs"])
def test_everything_else_needs_sign_in(anon, path):
    r = anon.get(path)
    assert r.status_code == 401 and r.json().get("auth_required") is True


def test_me(client):
    assert client.get("/api/me").json()["email"] == "tester@example.com"


def test_settings_have_no_secrets(client):
    s = client.get("/api/settings").json()
    assert "capital" in s and "max_option_order_value" in s
    assert not any(k in s for k in ("upstox_api_key", "upstox_api_secret", "upstox_access_token"))


def test_upstox_status_without_token(client):
    st = client.get("/api/upstox/status").json()
    assert st["connected"] is False


def test_books_crud(client):
    r = client.post("/api/books", json={"kind": "trade", "date": "2026-12-01", "strategy": "ema", "symbol": "nifty ce",
                                        "side": "LONG", "qty": 75, "entry_price": 100, "exit_price": 110, "charges": 20})
    assert r.status_code == 200
    body = r.json()
    assert body["summary"]["trading_pnl"] == 730 and body["entries"][0]["symbol"] == "NIFTY CE"
    entry_id = body["entries"][0]["entry_id"]
    assert client.get("/api/books", params={"start": "2026-12-02"}).json()["summary"]["trades"] == 0
    assert client.delete(f"/api/books/{entry_id}").json()["summary"]["trades"] == 0
    assert client.delete(f"/api/books/{entry_id}").status_code == 404
    assert client.post("/api/books", json={"kind": "trade", "symbol": "X"}).status_code == 422
    assert client.get("/api/books", params={"mode": "nope"}).status_code == 422


def test_tracker_empty(client):
    assert client.get("/api/tracker").json() == {"orders": [], "counts": {"active": 0, "closed": 0, "failed": 0, "all": 0}}


def test_trading_mode_switch_and_paper_reset(client):
    st = client.get("/api/trading").json()
    assert st["mode"] == "live", "live is the default"
    assert st["paper"]["cash"] == st["paper"]["starting_cash"] > 0
    assert client.post("/api/trading/mode", json={"mode": "paper"}).json()["mode"] == "paper"
    assert client.get("/api/trading").json()["mode"] == "paper"
    assert client.post("/api/trading/mode", json={"mode": "yolo"}).status_code == 422
    assert client.post("/api/trading/paper/reset", json={"starting_cash": 100000}).json()["paper"]["cash"] == 100000
    assert client.post("/api/trading/paper/reset", json={"starting_cash": -5}).status_code == 422
    assert client.post("/api/trading/mode", json={"mode": "live"}).json()["mode"] == "live"


def test_storage_endpoints(client):
    u = client.get("/api/storage/usage").json()
    assert {i["id"] for i in u["items"]} == {"runs", "ema", "prices"}
    assert client.post("/api/storage/clear", json={"what": "everything"}).status_code == 422
    assert client.delete("/api/runs/999").status_code == 404
    assert client.post("/api/storage/clear", json={"what": "prices"}).json()["message"].startswith("Deleted")


def test_ema_endpoints_without_upstox(client):
    assert client.get("/api/ema/backtest/latest").status_code == 404
    assert client.post("/api/ema/backtest", json={"fast": 30, "slow": 9}).status_code == 422, "bad settings are rejected first"
    assert client.post("/api/ema/options/place", json={"confirm_token": "made-up"}).status_code == 422
    assert client.get("/api/ema/options/positions").json()["positions"] == []


def test_52w_order_with_made_up_token_is_refused(client):
    r = client.post("/api/orders/place", json={"confirm_token": "made-up"})
    assert r.status_code == 400 and "preview" in r.json()["detail"].lower()


def test_push_info(client):
    info = client.get("/api/push").json()
    assert set(info) >= {"configured", "public_key", "reminders", "devices"}
    assert client.post("/api/push/subscribe", json={"endpoint": "http://not-https", "keys": {}}).status_code == 400
