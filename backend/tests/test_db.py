"""
SQLite database tests on a temporary file (your real backend/db is untouched).
Run:  .venv/bin/python -m tests.test_db
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pandas as pd

from screener.repositories import Repositories


def main():
    tmp = Path(tempfile.mkdtemp()) / "test.sqlite3"
    repos = Repositories.for_db_file(tmp)
    overrides = {"data_source": "dummy", "allow_dummy_fallback": True, "symbols": ["TCS", "INFY", "RELIANCE", "ITC"],
                 "db_path": str(tmp)}

    from screener.pipeline import ScreenerPipeline

    result = ScreenerPipeline.from_overrides(overrides).run(save=False, verbose=False)
    run_id = repos.runs.save(result, keep_runs=2)
    back = repos.runs.latest()
    assert back["run_id"] == run_id and back["run_at"] == result["run_at"]
    assert back["settings"] == result["settings"]
    assert back["backtest"]["summary"] == result["backtest"]["summary"]
    assert back["backtest"]["report"] == result["backtest"]["report"]
    for key in ("ledger", "equity_curve", "monthly", "yearly", "per_symbol", "exit_breakdown"):
        a, b = result["backtest"][key], back["backtest"][key]
        assert len(a) == len(b), key
        for ra, rb in zip(a, b):
            for k, v in ra.items():
                assert rb.get(k) == v, (key, k, v, rb.get(k))
    assert [s["symbol"] for s in back["signals"]] == [s["symbol"] for s in result["signals"]]
    json.dumps(back, allow_nan=False)
    print(f"run round trip OK: {len(back['backtest']['ledger'])} ledger rows, "
          f"{len(back['backtest']['equity_curve'])} equity points")

    repos.runs.save(result, keep_runs=2)
    repos.runs.save(result, keep_runs=2)
    runs = repos.runs.list()
    assert len(runs) == 2 and repos.runs.get(run_id) is None, "oldest run pruned"
    print("pruning OK: keep_runs=2 keeps", [r["run_id"] for r in runs])

    prices = pd.DataFrame({"Date": pd.bdate_range("2024-01-01", periods=5), "Open": [1, 2, 3, 4, 5.0],
                           "High": [2, 3, 4, 5, 6.0], "Low": [0.5, 1, 2, 3, 4.0], "Close": [1.5, 2.5, 3.5, 4.5, 5.5],
                           "Volume": [10, 20, 30, 40, 50]})
    repos.prices.replace("upstox", "TCS", prices)
    got = repos.prices.load("upstox", ["TCS"])
    assert len(got) == 5 and got["Close"].tolist() == prices["Close"].tolist()
    assert repos.prices.fetch_info("upstox", ["TCS"])["TCS"][1] == "2024-01-01"
    print("prices OK")

    repos.universe.replace([{"symbol": "TCS", "name": "TCS Ltd.", "industry": "IT", "isin": "INE467B01029"}])
    rows, refreshed = repos.universe.load()
    assert rows[0]["isin"] == "INE467B01029" and refreshed
    print("universe OK")

    repos.orders.add({"time": "2026-11-29T10:00:00+05:30", "mode": "paper", "action": "BUY", "symbol": "TCS", "qty": 2,
                  "price": 2500.0, "status": "PAPER_FILLED"})
    assert repos.orders.all()[0]["symbol"] == "TCS"
    repos.kv.set("upstox_access_token", "secret")
    assert repos.kv.get("upstox_access_token")[0] == "secret"
    print("orders + kv OK")
    print("stats:", repos.stats.stats())
    print("all database tests passed")


if __name__ == "__main__":
    main()
