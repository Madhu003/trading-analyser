"""Reports are built only from the app's own records, across every system."""
from __future__ import annotations

import json

from app.services.reports import ReportsService
from crypto.bot import STATE_KEY


def seed(r):
    r.tool_positions.add({"symbol": "TCS", "qty": 2, "fill_price": 3000, "exit_price": 3300, "status": "CLOSED", "pnl": 600,
                          "exit_reason": "TGT Hit", "opened_at": "2026-12-01T10:00:00", "closed_at": "2026-12-03T10:00:00", "mode": "live"})
    r.tool_positions.add({"symbol": "INFY", "qty": 5, "fill_price": 1500, "status": "OPEN", "opened_at": "2026-12-04T10:00:00", "mode": "live"})
    r.options.add({"strategy": "ema", "trading_symbol": "NIFTY 25000 CE", "instrument_key": "k", "option_type": "CE", "qty": 75,
                   "entry_price": 100, "exit_price": 120, "status": "CLOSED", "pnl": 1500, "charges": 50, "segment": "option",
                   "plan_id": 3, "created_at": "2026-12-05T09:30:00", "closed_at": "2026-12-05T11:00:00", "mode": "live"})
    r.options.add({"strategy": "ema", "trading_symbol": "RELIANCE", "instrument_key": "k2", "qty": 10, "entry_price": 2500,
                   "status": "OPEN", "segment": "equity", "created_at": "2026-12-06T09:30:00", "mode": "live"})


def test_every_system_in_one_generic_list(repos):
    seed(repos)
    d = ReportsService(repos).reports(mode="live")
    by = {r["symbol"]: r for r in d["rows"]}
    assert by["TCS"]["asset"] == "equity" and by["TCS"]["source"] == "Manual" and by["TCS"]["system"] == "52w"
    assert by["NIFTY 25000 CE"]["asset"] == "equity_option" and by["NIFTY 25000 CE"]["source"] == "Auto"
    assert by["NIFTY 25000 CE"]["pnl"] == 1450           # net of charges
    assert by["RELIANCE"]["asset"] == "equity" and by["RELIANCE"]["system"] == "ema"
    s = d["summary"]
    assert s["realised_pnl"] == 2050 and s["trades"] == 2 and s["open"] == 2 and s["open_invested"] == 7500 + 25000
    assert {x["key"] for x in s["by_asset"]} == {"Equity shares", "Equity option"}
    assert {x["key"] for x in s["by_source"]} == {"Manual", "Auto"}


def test_ledger_has_buys_sells_and_charges(repos):
    seed(repos)
    led = ReportsService(repos).reports(mode="live")["ledger"]
    kinds = {(e["symbol"], e["kind"]): e["amount"] for e in led}
    assert kinds[("TCS", "buy")] == -6000 and kinds[("TCS", "sell")] == 6600
    assert kinds[("NIFTY 25000 CE", "charge")] == -50


def test_period_filters_closed_trades_not_open_ones(repos):
    seed(repos)
    d = ReportsService(repos).reports(start="2026-12-05", mode="live")
    assert {r["symbol"] for r in d["rows"]} == {"NIFTY 25000 CE", "INFY", "RELIANCE"}


def test_paper_crypto_manual_and_auto(repos):
    pos = {"id": "dry-1", "position_id": "dry-1", "symbol": "BTCUSDT", "order_type": "LONG", "quantity": "0.01", "entry_price": "50000",
           "leverage": "2", "created_at": "2026-12-06T04:00:00+00:00", "trade_currency": "INR"}
    st = {"paper": {"positions": {}, "closed": [{**pos, "exit_price": "51000", "pnl": 700, "reason": "Opposite crossover", "closed_at": "2026-12-06T08:00:00+00:00"}]},
          "manual_paper": {"positions": {"ETHUSDT": {**pos, "id": "dry-2", "position_id": "dry-2", "symbol": "ETHUSDT", "manual": True}}, "closed": []}}
    repos.kv.set(STATE_KEY, json.dumps(st))
    d = ReportsService(repos).reports(mode="paper")
    by = {r["symbol"]: r for r in d["rows"]}
    assert by["BTCUSDT"]["source"] == "Auto" and by["BTCUSDT"]["asset"] == "crypto_future" and by["BTCUSDT"]["closed_at"].endswith("+05:30")
    assert by["ETHUSDT"]["source"] == "Manual" and by["ETHUSDT"]["status"] == "open"
    assert d["summary"]["realised_pnl"] == 700
    assert ReportsService(repos).reports(mode="live")["rows"] == []


def test_endpoint(client):
    r = client.get("/api/reports")
    assert r.status_code == 200 and r.json()["rows"] == []
