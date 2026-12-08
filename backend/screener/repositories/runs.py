"""Screen + backtest runs: the runs table plus one table per result section, keyed by run_id."""
from __future__ import annotations

import logging

from sqlalchemy import delete, func, insert, select

from ..constants import LOGGER_NAME
from ..db import RUN_SECTION_TABLES, SECTIONS, Run, clean_value, json_safe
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
BOOL_SIGNAL_FIELDS = ("fresh_breakout", "size_capped", "filters_ok")


def _get(d: dict, path: tuple):
    for p in path:
        d = d.get(p) if isinstance(d, dict) else None
    return d


def _put(d: dict, path: tuple, value):
    for p in path[:-1]:
        d = d.setdefault(p, {})
    d[path[-1]] = value


def _row(row: dict) -> dict:
    return json_safe({k: clean_value(v) if not isinstance(v, (dict, list)) else v for k, v in row.items()})


class RunRepository(Repository):
    def save(self, result: dict, keep_runs: int = 30) -> int:
        """`result` must be JSON-able (ResultSerializer.to_jsonable). Returns the new run_id."""
        with self.db.conn() as c:
            run_id = c.execute(insert(Run).values(
                run_at=result["run_at"], data_source=result.get("data_source"), market_date=result.get("market_date"),
                live_prices=bool(result.get("live_prices")),
                **{col: json_safe(_get(result, path)) for col, path in RUN_JSON.items()}).returning(Run.run_id)).scalar_one()
            for table, path in RUN_TABLES.items():
                rows = _get(result, path) or []
                if rows:
                    c.execute(insert(SECTIONS[table]), [{"run_id": run_id, "seq": i, "data": _row(r)} for i, r in enumerate(rows)])
            if keep_runs > 0:  # older runs go, their section rows with them
                old = [r for (r,) in c.execute(select(Run.run_id).order_by(Run.run_id.desc()).offset(keep_runs))]
                if old:
                    for model in SECTIONS.values():
                        c.execute(delete(model).where(model.run_id.in_(old)))
                    c.execute(delete(Run).where(Run.run_id.in_(old)))
        log.info("[DB] saved run %s", run_id)
        return run_id

    def get(self, run_id: int | None = None) -> dict | None:
        """One run (the latest when run_id is None), rebuilt into the pipeline's result shape."""
        with self.db.conn() as c:
            if run_id is None:
                run_id = c.execute(select(func.max(Run.run_id))).scalar()
            rows = self.db.records(c, select(Run).where(Run.run_id == run_id)) if run_id is not None else []
            if not rows:
                return None
            row = rows[0]
            sections = {t: [d for (d,) in c.execute(select(m.data).where(m.run_id == run_id).order_by(m.seq))]
                        for t, m in SECTIONS.items()}
        result: dict = {"run_id": row["run_id"], "run_at": row["run_at"], "data_source": row["data_source"],
                        "market_date": row["market_date"], "live_prices": bool(row["live_prices"])}
        for col, path in RUN_JSON.items():
            _put(result, path, row[col])
        for table, path in RUN_TABLES.items():
            _put(result, path, sections[table])
        for sig in result.get("signals", []):
            for k in BOOL_SIGNAL_FIELDS:
                if k in sig and sig[k] is not None:
                    sig[k] = bool(sig[k])
        return result

    def latest(self) -> dict | None:
        return self.get(None)

    def list(self, limit: int = 50) -> list[dict]:
        with self.db.conn() as c:
            rows = self.db.records(c, select(Run.run_id, Run.run_at, Run.data_source, Run.market_date, Run.summary, Run.trust)
                                   .order_by(Run.run_id.desc()).limit(limit))
        for r in rows:
            m = r.pop("summary") or {}
            t = r.pop("trust") or {}
            r.update(cagr_pct=m.get("cagr_pct"), benchmark_cagr_pct=m.get("benchmark_cagr_pct"),
                     max_drawdown_pct=m.get("max_drawdown_pct"), closed_trades=m.get("closed_trades"),
                     trust_score=t.get("score"))
        return rows
