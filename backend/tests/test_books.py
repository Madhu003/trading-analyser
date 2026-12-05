"""
Bookkeeping, order tracker and storage manager, against a throwaway SQLite database.
Run:  .venv/bin/python -m tests.test_books
"""
from __future__ import annotations

from app.errors import NotFound, Unprocessable
from app.services.books import BooksService
from app.services.storage import StorageService
from app.services.tracker import TrackerService
from tests.temp_schema import temp_schema


def raises(fn, err) -> bool:
    try:
        fn()
    except err:
        return True
    return False


def main():
    with temp_schema() as r:
        b = BooksService(r)
        b.add({"date": "2026-11-03", "kind": "trade", "strategy": "ema", "symbol": "nifty 25000 ce", "side": "LONG",
               "qty": 75, "entry_price": 100, "exit_price": 120, "charges": 50})            # +1450
        b.add({"date": "2026-11-10", "kind": "trade", "strategy": "ema", "symbol": "NIFTY FUT", "side": "SHORT",
               "qty": 75, "entry_price": 25000, "exit_price": 25010, "charges": 40})        # -790
        b.add({"date": "2026-12-01", "kind": "charge", "amount": 300, "note": "AMC"})       # -300
        b.add({"date": "2026-12-01", "kind": "deposit", "amount": 50000})
        b.add({"date": "2026-12-02", "kind": "withdrawal", "amount": 10000})
        # a closed app position counts as a trade too
        r.tool_positions.add({"symbol": "TCS", "qty": 2, "fill_price": 3000, "exit_price": 3300, "status": "CLOSED",
                              "pnl": 600, "exit_reason": "TGT Hit", "closed_at": "2026-12-03T10:00:00"})
        m = b.books()["summary"]
        assert m["trading_pnl"] == 1450 - 790 + 600, m
        assert m["realised_pnl"] == 1450 - 790 + 600 - 300, m
        assert m["trades"] == 3 and m["wins"] == 2 and m["net_added"] == 40000, m
        assert {x["strategy"]: x["trades"] for x in m["by_strategy"]} == {"ema": 2, "52w": 1, "other": 0}, m["by_strategy"]
        assert [x["month"] for x in m["by_month"]] == ["2026-11", "2026-12"]
        assert b.books("2026-12-01")["summary"]["trades"] == 1, "date filter"
        entries = b.books()["entries"]
        assert entries[0]["symbol"] == "TCS" and entries[0]["source"] == "app"
        manual = next(e for e in entries if e["source"] == "manual" and e["kind"] == "charge")
        assert b.delete(manual["entry_id"])["summary"]["realised_pnl"] == 1450 - 790 + 600
        assert raises(lambda: b.delete(999999), NotFound)
        assert raises(lambda: b.add({"kind": "trade", "symbol": "X", "qty": 1, "entry_price": 1}), Unprocessable)
        assert raises(lambda: b.add({"kind": "nope"}), Unprocessable)
        print("books OK: trades long/short, charges, capital flows, app trades, filters, delete, validation")

        # tracker: a GTT buy that became a position, a failed buy, a sell
        buy = r.orders.add({"time": "2026-12-03T09:20:00", "mode": "live", "action": "BUY", "symbol": "INFY", "qty": 3,
                            "price": 1500, "status": "GTT_PLACED", "gtt_id": "G1"})
        r.tool_positions.add({"symbol": "INFY", "qty": 3, "status": "OPEN", "buy_order_row": buy, "fill_price": 1501})
        r.orders.add({"time": "2026-12-03T09:21:00", "mode": "live", "action": "BUY", "symbol": "SBIN", "qty": 3,
                      "price": 800, "status": "FAILED", "message": "static IP"})
        sell = r.orders.add({"time": "2026-12-03T09:22:00", "mode": "live", "action": "SELL", "symbol": "TCS", "qty": 2,
                             "status": "SELL_PLACED", "order_id": "O1"})
        r.orders.update(sell, broker_status="order complete")
        t = {o["symbol"]: o for o in TrackerService(r).orders()["orders"]}
        assert (t["INFY"]["stage"], t["INFY"]["done"]) == ("holding", 3)
        assert t["SBIN"]["stage"] == "failed" and t["SBIN"]["detail"] == "static IP"
        assert t["TCS"]["stage"] == "filled" and t["INFY"]["strategy"] == "52w"
        print("tracker OK: holding, failed, filled; strategy defaults to 52w")

        # storage: delete runs (keep latest), ema, prices
        s = StorageService(r)
        for i in range(3):
            r.runs.save({"run_at": f"2026-12-0{i + 1}T10:00:00", "signals": [{"symbol": "TCS"}],
                         "backtest": {"ledger": [{"a": i}], "equity_curve": [{"e": 1}]}}, keep_runs=0)
        r.kv.set("ema_last_backtest", "{}")
        latest = r.runs.latest()["run_id"]
        assert "kept the latest" in s.clear("runs", keep_latest=True)["message"]
        assert [x["run_id"] for x in r.runs.list()] == [latest]
        s.delete_run(latest)
        assert r.runs.list() == [] and raises(lambda: s.delete_run(latest), NotFound)
        r.runs.save({"run_at": "2026-12-05T10:00:00", "backtest": {"ledger": [{"a": 1}]}}, keep_runs=0)
        s.clear("runs")
        assert r.runs.list() == []
        s.clear("ema")
        assert r.kv.get("ema_last_backtest") == (None, None)
        s.clear("prices")
        u = s.usage()
        assert {i["id"]: i["rows"] for i in u["items"]} == {"runs": 0, "ema": 0, "prices": 0}, u
        assert len(r.orders.all()) == 3 and len(r.journal.all()) == 4, "storage clear must not touch orders / books"
        print("storage OK: delete runs (all / keep latest / one), EMA, prices; orders and books untouched")
    print("books tests passed")


if __name__ == "__main__":
    main()


def test_books_suite():
    """The original end-to-end checks of this file, run by pytest."""
    main()
