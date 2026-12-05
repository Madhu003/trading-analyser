"""What takes space in the database, and deleting old backtests / the price cache."""
from __future__ import annotations

from screener.repositories import Repositories

from ..errors import NotFound, Unprocessable
from .ema import LAST_BACKTEST_KEY

MB = 1e6


class StorageService:
    def __init__(self, repos: Repositories):
        self.repos = repos

    def usage(self) -> dict:
        info = self.repos.storage.sizes()
        size, counts = info["tables"], info["counts"]
        group = lambda tables: sum(size.get(t, 0) for t in tables)   # noqa: E731
        runs = group(self.repos.storage.GROUPS["runs"])
        prices = group(self.repos.storage.GROUPS["prices"])
        total = sum(size.values())
        items = [
            {"id": "runs", "label": "52-week breakout backtests", "mb": round(runs / MB, 2), "rows": counts["runs"],
             "detail": f"{counts['runs']} saved runs (trades, equity curves, reports)",
             "effect": "Old results disappear. The next “Run scan + backtest” makes a fresh one."},
            {"id": "ema", "label": "9/21 EMA backtest", "mb": round((counts["ema"] or 0) / MB, 2), "rows": 1 if counts["ema"] else 0,
             "detail": "the last saved EMA backtest" if counts["ema"] else "nothing saved",
             "effect": "The EMA backtest page is empty until you run it again."},
            {"id": "prices", "label": "Downloaded price history", "mb": round(prices / MB, 2), "rows": counts["prices"],
             "detail": f"{counts['prices']:,} daily candles for {counts['symbols']} stocks (a cache)",
             "effect": "The next run downloads prices from Upstox again (about 30 s, needs Upstox connected)."},
        ]
        other = total - runs - prices
        return {"total_mb": round(total / MB, 2), "other_mb": round(other / MB, 2), "items": items,
                "note": "Orders, positions, books and settings are never deleted here."}

    def clear(self, what: str, keep_latest: bool = False) -> dict:
        if what == "runs":
            n = self.repos.storage.delete_runs(keep_latest)
            msg = f"Deleted {n} backtest run{'s' if n != 1 else ''}" + (" (kept the latest)" if keep_latest else "")
        elif what == "ema":
            self.repos.kv.delete(LAST_BACKTEST_KEY)
            msg = "Deleted the saved EMA backtest"
        elif what == "prices":
            n = self.repos.storage.delete_prices()
            msg = f"Deleted {n:,} cached candles"
        else:
            raise Unprocessable("what must be runs, ema or prices")
        return {"message": msg, **self.usage()}

    def delete_run(self, run_id: int) -> dict:
        if not self.repos.storage.delete_run(run_id):
            raise NotFound(f"Run {run_id} not found")
        return {"message": f"Deleted run #{run_id}", **self.usage()}
