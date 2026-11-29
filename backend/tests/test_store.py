"""
Round-trip test for the Google Sheet store against an in-memory fake spreadsheet.
Run:  .venv/bin/python -m tests.test_store
"""
from __future__ import annotations

import json
import re

from screener.pipeline import run
from screener.store import LEDGER_KEYS, SheetStore, StoreError


class FakeWS:
    def __init__(self, title, sid, rows, cols):
        self.title, self.id, self.row_count, self.col_count = title, sid, rows, cols
        self.values: list[list] = []


class FakeSpreadsheet:
    """Implements just the gspread.Spreadsheet calls SheetStore uses."""

    def __init__(self):
        self.ws: dict[str, FakeWS] = {}
        self.calls = 0

    def _tab(self, rng):
        m = re.match(r"^'((?:[^']|'')*)'", rng)
        return m.group(1).replace("''", "'")

    def worksheets(self):
        self.calls += 1
        return list(self.ws.values())

    def batch_update(self, body):
        self.calls += 1
        for r in body["requests"]:
            if "addSheet" in r:
                p = r["addSheet"]["properties"]
                g = p["gridProperties"]
                self.ws[p["title"]] = FakeWS(p["title"], len(self.ws) + 1, g["rowCount"], g["columnCount"])
            elif "updateSheetProperties" in r:
                p = r["updateSheetProperties"]["properties"]
                ws = next(w for w in self.ws.values() if w.id == p["sheetId"])
                ws.row_count = p["gridProperties"]["rowCount"]
                ws.col_count = p["gridProperties"]["columnCount"]

    def values_batch_clear(self, body):
        self.calls += 1
        for rng in body["ranges"]:
            self.ws[self._tab(rng)].values = []

    def values_batch_update(self, body):
        self.calls += 1
        assert body["valueInputOption"] == "RAW"
        for item in body["data"]:
            ws = self.ws[self._tab(item["range"])]
            assert len(item["values"]) <= ws.row_count, f"{ws.title}: grid too small"
            json.dumps(item["values"])  # must be JSON-serialisable for the real API
            ws.values = [list(r) for r in item["values"]]

    def values_batch_get(self, ranges, params=None):
        self.calls += 1
        out = []
        for rng in ranges:
            vals = [[c for c in row] for row in self.ws[self._tab(rng)].values]
            # the real API drops trailing empty cells
            vals = [row[: max((i + 1 for i, c in enumerate(row) if c != ""), default=0)] for row in vals]
            out.append({"range": rng, "values": vals})
        return {"valueRanges": out}

    def values_append(self, rng, params, body):
        self.calls += 1
        self.ws[self._tab(rng)].values.extend(body["values"])


def main():
    sh = FakeSpreadsheet()
    sh.ws["Sheet1"] = FakeWS("Sheet1", 99, 1000, 26)          # the user's own tab
    sh.ws["Sheet1"].values = [["my", "own", "data"]]
    store = SheetStore(sh, "fake-id")

    result = run({"data_source": "dummy", "allow_dummy_fallback": True, "symbols": ["TCS", "INFY", "RELIANCE", "ITC"]},
                 save=False, verbose=False)
    sh.calls = 0
    store.save_run(result)
    print("API calls for one save:", sh.calls)
    assert sh.ws["Sheet1"].values == [["my", "own", "data"]], "user tab must be untouched"

    back = store.load_latest()
    assert back["run_at"] == result["run_at"]
    assert back["settings"]["timeframe"] == result["settings"]["timeframe"]
    assert back["backtest"]["summary"] == result["backtest"]["summary"]
    assert back["backtest"]["report"] == result["backtest"]["report"]
    led_a, led_b = result["backtest"]["ledger"], back["backtest"]["ledger"]
    assert len(led_a) == len(led_b) and len(led_a) > 0
    for a, b in zip(led_a, led_b):
        for k in LEDGER_KEYS:
            assert a.get(k) == b.get(k), (k, a.get(k), b.get(k))
    for key in ("equity_curve", "monthly", "yearly", "per_symbol", "exit_breakdown"):
        assert len(back["backtest"][key]) == len(result["backtest"][key]), key
    assert back["backtest"]["equity_curve"][-1]["equity"] == result["backtest"]["equity_curve"][-1]["equity"]
    assert len(back["signals"]) == len(result["signals"])
    print("round trip OK:", len(led_b), "ledger rows,", len(back["backtest"]["equity_curve"]), "equity points")

    store.save_run(result)  # second save: overwrite own tabs, append log
    assert len(sh.ws["Run_Log"].values) == 3, "header + 2 runs"

    # guard: a foreign tab with an app tab name must stop the save
    sh2 = FakeSpreadsheet()
    sh2.ws["Portfolio"] = FakeWS("Portfolio", 1, 100, 10)
    sh2.ws["Portfolio"].values = [["user's", "portfolio"]]
    try:
        SheetStore(sh2, "x").save_run(result)
        raise AssertionError("should have refused")
    except StoreError as exc:
        assert "Portfolio" in str(exc)
    assert sh2.ws["Portfolio"].values == [["user's", "portfolio"]]
    print("guard OK: refuses to overwrite a tab it didn't create")

    rows = [{"symbol": "TCS", "name": "TCS Ltd.", "industry": "IT", "isin": "INE467B01029"}]
    store.save_universe(rows)
    got, refreshed = store.load_universe()
    assert got == rows and refreshed
    back2 = store.load_latest()  # universe save must not wipe run meta
    assert back2["run_at"] == result["run_at"]
    print("universe OK; all store tests passed")


if __name__ == "__main__":
    main()
