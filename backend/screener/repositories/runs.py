"""Screen + backtest runs: the runs table plus one table per result section, keyed by run_id."""
from __future__ import annotations

import json
import logging

from ..constants import LOGGER_NAME
from .base import Repository

log = logging.getLogger(LOGGER_NAME)

# run tables: table -> where the rows live in the (JSON-able) result
RUN_TABLES = {
    "signals": ("signals",),
    "ledger": ("backtest", "ledger"),
    "equity_curve": ("backtest", "equity_curve"),
    "monthly_returns": ("backtest", "monthly"),
    "yearly": ("backtest", "yearly"),
    "exit_breakdown": ("backtest", "exit_breakdown"),
    "per_symbol": ("backtest", "per_symbol"),
}
RUN_JSON = {  # runs column -> result path
    "settings": ("settings",), "summary": ("backtest", "summary"), "portfolio": ("backtest", "portfolio"),
    "trust": ("backtest", "trust"), "report": ("backtest", "report"),
}
BOOL_SIGNAL_FIELDS = ("fresh_breakout", "size_capped")


def _get(d: dict, path: tuple):
    for p in path:
        d = d.get(p) if isinstance(d, dict) else None
    return d


def _put(d: dict, path: tuple, value):
    for p in path[:-1]:
        d = d.setdefault(p, {})
    d[path[-1]] = value


class RunRepository(Repository):
    def save(self, result: dict, keep_runs: int = 30) -> int:
        """`result` must be JSON-able (ResultSerializer.to_jsonable). Returns the new run_id."""
        db = self.db
        with db.lock, db.conn() as c:
            cur = c.execute(
                "INSERT INTO runs (run_at, data_source, market_date, live_prices, settings, summary, portfolio, trust, report)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (result["run_at"], result.get("data_source"), result.get("market_date"), int(bool(result.get("live_prices"))),
                 *[json.dumps(_get(result, path)) for path in RUN_JSON.values()]))
            run_id = cur.lastrowid
            for table, path in RUN_TABLES.items():
                db.insert_records(c, table, _get(result, path) or [], {"run_id": run_id})
            if keep_runs > 0:
                self._prune(c, keep_runs)
        log.info("[DB] saved run %s to %s", run_id, db.path.name)
        return run_id

    def _prune(self, c, keep_runs: int) -> None:
        old = [r[0] for r in c.execute("SELECT run_id FROM runs ORDER BY run_id DESC LIMIT -1 OFFSET ?", (keep_runs,))]
        if not old:
            return
        marks = ",".join("?" * len(old))
        for table in RUN_TABLES:
            if self.db.columns(c, table):
                c.execute(f'DELETE FROM "{table}" WHERE run_id IN ({marks})', old)
        c.execute(f"DELETE FROM runs WHERE run_id IN ({marks})", old)

    def get(self, run_id: int | None = None) -> dict | None:
        """One run (the latest when run_id is None), rebuilt into the pipeline's result shape."""
        db = self.db
        with db.conn() as c:
            row = c.execute("SELECT * FROM runs WHERE run_id = COALESCE(?, (SELECT MAX(run_id) FROM runs))",
                            (run_id,)).fetchone()
            if not row:
                return None
            row = dict(row)
            result: dict = {"run_id": row["run_id"], "run_at": row["run_at"], "data_source": row["data_source"],
                            "market_date": row["market_date"], "live_prices": bool(row["live_prices"])}
            for col, path in RUN_JSON.items():
                _put(result, path, json.loads(row[col]) if row[col] else None)
            for table, path in RUN_TABLES.items():
                rows = []
                if db.columns(c, table):
                    rows = db.records(c, f'SELECT * FROM "{table}" WHERE run_id = ? ORDER BY rowid', (row["run_id"],))
                    for r in rows:
                        r.pop("run_id", None)
                _put(result, path, rows)
        for sig in result.get("signals", []):  # booleans come back as 0/1
            for k in BOOL_SIGNAL_FIELDS:
                if k in sig and sig[k] is not None:
                    sig[k] = bool(sig[k])
        return result

    def latest(self) -> dict | None:
        return self.get(None)

    def list(self, limit: int = 50) -> list[dict]:
        with self.db.conn() as c:
            rows = self.db.records(c, "SELECT run_id, run_at, data_source, market_date, summary, trust FROM runs "
                                      "ORDER BY run_id DESC LIMIT ?", (limit,))
        for r in rows:
            m = json.loads(r.pop("summary") or "{}")
            t = json.loads(r.pop("trust") or "{}")
            r.update(cagr_pct=m.get("cagr_pct"), benchmark_cagr_pct=m.get("benchmark_cagr_pct"),
                     max_drawdown_pct=m.get("max_drawdown_pct"), closed_trades=m.get("closed_trades"),
                     trust_score=t.get("score"))
        return rows
