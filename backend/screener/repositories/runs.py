"""Screen + backtest runs: the runs table plus one table per result section, keyed by run_id."""
from __future__ import annotations

import json
import logging

from ..constants import LOGGER_NAME
from ..db import RUN_SECTION_TABLES, clean_value, json_safe, to_json
from .base import Repository

log = logging.getLogger(LOGGER_NAME)

# run tables: table -> where the rows live in the (JSON-able) result
RUN_TABLES = {  # keys must match db.RUN_SECTION_TABLES
    "signals": ("signals",),
    "ledger": ("backtest", "ledger"),
    "equity_curve": ("backtest", "equity_curve"),
    "monthly_returns": ("backtest", "monthly"),
    "yearly": ("backtest", "yearly"),
    "exit_breakdown": ("backtest", "exit_breakdown"),
    "per_symbol": ("backtest", "per_symbol"),
}
assert set(RUN_TABLES) == set(RUN_SECTION_TABLES)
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
        with self.db.conn() as c:
            run_id = c.execute(
                "INSERT INTO runs (run_at, data_source, market_date, live_prices, settings, summary, portfolio, trust, report)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING run_id",
                (result["run_at"], result.get("data_source"), result.get("market_date"), bool(result.get("live_prices")),
                 *[to_json(_get(result, path)) for path in RUN_JSON.values()])).fetchone()["run_id"]
            for table, path in RUN_TABLES.items():
                rows = _get(result, path) or []
                if rows:
                    with c.cursor().copy(f"COPY {table} (run_id, seq, data) FROM STDIN") as copy:
                        for seq, row in enumerate(rows):
                            copy.write_row((run_id, seq, json.dumps(json_safe({k: clean_value(v) if not isinstance(v, (dict, list)) else v
                                                                                for k, v in row.items()}))))
            if keep_runs > 0:  # older runs go, their section rows with them (ON DELETE CASCADE)
                c.execute("DELETE FROM runs WHERE run_id IN (SELECT run_id FROM runs ORDER BY run_id DESC OFFSET %s)",
                          (keep_runs,))
        log.info("[DB] saved run %s to %s", run_id, self.db.schema)
        return run_id

    def get(self, run_id: int | None = None) -> dict | None:
        """One run (the latest when run_id is None), rebuilt into the pipeline's result shape."""
        with self.db.conn() as c:
            row = c.execute("SELECT * FROM runs WHERE run_id = COALESCE(%s::bigint, (SELECT MAX(run_id) FROM runs))",
                            (run_id,)).fetchone()
            if not row:
                return None
            union = " UNION ALL ".join(f"SELECT '{t}' AS section, seq, data FROM {t} WHERE run_id = %(id)s" for t in RUN_TABLES)
            sections = c.execute(f"{union} ORDER BY section, seq", {"id": row["run_id"]}).fetchall()
        result: dict = {"run_id": row["run_id"], "run_at": row["run_at"], "data_source": row["data_source"],
                        "market_date": row["market_date"], "live_prices": bool(row["live_prices"])}
        for col, path in RUN_JSON.items():
            _put(result, path, row[col])
        grouped: dict[str, list] = {t: [] for t in RUN_TABLES}
        for s in sections:
            grouped[s["section"]].append(s["data"])
        for table, path in RUN_TABLES.items():
            _put(result, path, grouped[table])
        for sig in result.get("signals", []):
            for k in BOOL_SIGNAL_FIELDS:
                if k in sig and sig[k] is not None:
                    sig[k] = bool(sig[k])
        return result

    def latest(self) -> dict | None:
        return self.get(None)

    def list(self, limit: int = 50) -> list[dict]:
        with self.db.conn() as c:
            rows = self.db.records(c, "SELECT run_id, run_at, data_source, market_date, summary, trust FROM runs "
                                      "ORDER BY run_id DESC LIMIT %s", (limit,))
        for r in rows:
            m = r.pop("summary") or {}
            t = r.pop("trust") or {}
            r.update(cagr_pct=m.get("cagr_pct"), benchmark_cagr_pct=m.get("benchmark_cagr_pct"),
                     max_drawdown_pct=m.get("max_drawdown_pct"), closed_trades=m.get("closed_trades"),
                     trust_score=t.get("score"))
        return rows
