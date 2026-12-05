"""
Tool portfolio lifecycle + separation from shares bought directly in Upstox.
Run:  .venv/bin/python -m tests.test_tool_portfolio
"""
from __future__ import annotations

from tests.temp_schema import temp_schema
from screener.orders import OrderGuardrails, OrderService
from screener.settings import Settings
from screener.tool_portfolio import ToolPortfolio
from screener.universe import Stock


def gtt(gid, symbol, entry=None, sl=None, tgt=None):
    leg = lambda s, st, oid=None, px=None: {"strategy": s, "status": st, "order_id": oid, "trigger_price": px}
    return {"gtt_order_id": gid, "symbol": symbol, "legs": [entry or leg("ENTRY", "SCHEDULED"),
                                                            sl or leg("STOPLOSS", "SCHEDULED", px=70),
                                                            tgt or leg("TARGET", "SCHEDULED", px=160)]}


def main():
    with temp_schema() as repos:
        check(repos)


def check(repos):
    tool = ToolPortfolio.for_repos(repos)
    orders = {}
    lookup = orders.get

    # 1) buy SBIN from the tool while 40 SBIN were already bought directly in Upstox
    pid = tool.opened(symbol="SBIN", qty=10, price=100, stop_loss=70, target=160, gtt_id="G1")
    assert tool.reconcile([gtt("G1", "SBIN")], {"SBIN": 40}, lookup) == []          # entry not fired yet
    assert tool.all()[0]["status"] == "PENDING" and tool.owned_qty() == {}
    print("pending OK: manual 40 SBIN are not counted as the tool's")

    # 2) entry fills at 101 -> OPEN; tool owns 10 of the 50 in the demat
    orders["E1"] = {"status": "complete", "avg_price": 101.0}
    ch = tool.reconcile([gtt("G1", "SBIN", entry={"strategy": "ENTRY", "status": "TRIGGERED", "order_id": "E1"})],
                        {"SBIN": 50}, lookup)
    p = tool.all()[0]
    assert ch and p["status"] == "OPEN" and p["fill_price"] == 101.0 and tool.owned_qty() == {"SBIN": 10}
    print("open OK: fill 101, tool owns 10 of 50 (40 are yours)")

    # 3) guardrails: second tool buy of SBIN blocked; 19 outside holdings don't fill the 20-slot portfolio
    s = Settings.load()
    g = OrderGuardrails(s, repos.orders, client=None)
    g.funds = lambda v: __import__("screener.orders", fromlist=["Check"]).Check("Funds available", True, True, "stub")
    held = {"SBIN": 50, **{f"X{i}": 5 for i in range(19)}}
    checks = {c.name: c for c in g.buy_checks("SBIN", 5, 100, 500, 70, 160, tool.active(), held)}
    assert not checks["Not already in tool portfolio"].ok and checks["Tool portfolio size"].ok
    checks = {c.name: c for c in g.buy_checks("HAL", 1, 4000, 4000, 2800, 6400, tool.active(), {"HAL": 10})}
    assert checks["Not already in tool portfolio"].ok
    assert checks["Also held outside the tool"].ok and not checks["Also held outside the tool"].blocking
    print("guardrails OK: duplicate tool buy blocked; manual holdings neither block nor use tool slots")

    # 4) sell from the tool only ever sells the tool's 10, never your 40
    repos.universe.replace([{"symbol": "SBIN", "name": "State Bank", "industry": "Bank", "isin": "INE062A01020"}])
    svc = OrderService(s)
    plan, chk = svc._sell_plan(Stock("SBIN", "State Bank", "Bank", "INE062A01020"), None, 120, {"SBIN": 50})
    c = {x.name: x for x in chk}
    assert plan["qty"] == 10 and plan["gtt_id"] == "G1" and c["Quantity"].ok and c["Your other shares untouched"].ok
    plan, chk = svc._sell_plan(Stock("SBIN", "State Bank", "Bank", "INE062A01020"), 50, 120, {"SBIN": 50})
    assert not {x.name: x for x in chk}["Quantity"].ok
    print("sell OK: default qty = tool's 10; asking for 50 is blocked")

    # 5) stop-loss leg fires -> CLOSED with P&L on the tool's 10 only
    orders["S1"] = {"status": "complete", "avg_price": 70.5}
    tool.reconcile([gtt("G1", "SBIN", entry={"strategy": "ENTRY", "status": "TRIGGERED", "order_id": "E1"},
                        sl={"strategy": "STOPLOSS", "status": "TRIGGERED", "order_id": "S1", "trigger_price": 70})],
                   {"SBIN": 40}, lookup)
    p = tool.all()[0]
    assert p["status"] == "CLOSED" and p["exit_reason"] == "SL Hit" and p["pnl"] == round((70.5 - 101) * 10, 2)
    assert tool.owned_qty() == {}
    print("stop-loss OK: closed at 70.5, P&L", p["pnl"], "— your 40 untouched")

    # 6) GTT cancelled before the entry filled -> CANCELLED
    tool.opened(symbol="DLF", qty=6, price=805, stop_loss=634, target=1288, gtt_id="G2")
    tool.reconcile([], {}, lookup)
    assert next(x for x in tool.all() if x["symbol"] == "DLF")["status"] == "CANCELLED"
    print("cancel OK")

    # 7) sell from the tool: filled -> CLOSED 'Sold from tool'; rejected -> back to OPEN with a warning
    for oid, st, expect in (("X1", "complete", "CLOSED"), ("X2", "rejected", "OPEN")):
        q = tool.opened(symbol="TCS", qty=2, price=2500, stop_loss=1750, target=4000, gtt_id=f"G-{oid}")
        orders[f"E-{oid}"] = {"status": "complete", "avg_price": 2500}
        tool.reconcile([gtt(f"G-{oid}", "TCS", entry={"strategy": "ENTRY", "status": "TRIGGERED", "order_id": f"E-{oid}"})],
                       {"TCS": 2}, lookup)
        tool.selling(q, order_id=oid)
        orders[oid] = {"status": st, "avg_price": 2600 if st == "complete" else None}
        tool.reconcile([], {"TCS": 2}, lookup)
        row = next(x for x in tool.all() if x["id"] == q)
        assert row["status"] == expect, (oid, row)
        if expect == "CLOSED":
            assert row["exit_reason"] == "Sold from tool" and row["pnl"] == 200.0
            print("sold OK: P&L", row["pnl"])
        else:
            assert "NO stop-loss" in row["note"]
            print("sell rejected OK: back to OPEN, warned that the GTT is gone")
            repos.tool_positions.update(q, status="CLOSED")

    # 8) shares disappear outside the tool and the GTT is gone -> CLOSED 'Closed outside tool'
    q = tool.opened(symbol="LT", qty=3, price=3700, stop_loss=2590, target=5920, gtt_id="G4")
    orders["E4"] = {"status": "complete", "avg_price": 3700}
    tool.reconcile([gtt("G4", "LT", entry={"strategy": "ENTRY", "status": "TRIGGERED", "order_id": "E4"})], {"LT": 15}, lookup)
    tool.reconcile([], {"LT": 12}, lookup)  # GTT gone, demat down to your own 12
    row = next(x for x in tool.all() if x["id"] == q)
    assert row["status"] == "CLOSED" and row["exit_reason"] == "Closed outside tool"
    print("closed-outside OK")
    print("all tool portfolio tests passed")


if __name__ == "__main__":
    main()


def test_tool_portfolio_suite():
    """The original end-to-end checks of this file, run by pytest."""
    main()
