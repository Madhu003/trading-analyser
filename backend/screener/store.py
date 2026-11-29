"""
Google Sheet as the database.

Every run is written to the spreadsheet in GOOGLE_SHEET_ID, and the API / UI read
the latest run back from it. Nothing is written to JSON/CSV files.

Tabs (all created and owned by the app):

  Portfolio        summary block + trade ledger, same layout as the tracking sheet
  Report           AmiBroker-style statistics
  Buy_Signals      this week's scan with qty / SL / TSL / target
  Equity_Curve     daily equity, buy & hold, drawdown
  Monthly_Returns  month-by-month % grid
  Yearly, Exit_Breakdown, Per_Symbol, Trust_Check
  Universe         NIFTY 100 constituents (symbol, ISIN, …) — refreshed weekly from NSE
  Run_Meta         key | JSON value — settings and summaries the UI needs to rebuild a run
  Run_Log          one row appended per run (history)

Safety: the app only writes to tabs it created (listed in Run_Meta.managed_tabs).
If a tab with one of these names already exists and isn't the app's, nothing is
written and you're asked to rename it — your own tabs are never overwritten.

API cost per save: ~4 calls (list tabs, create/resize tabs, batch clear, batch
write) + 1 append — well inside Google's 60 writes/minute quota.

Setup (one time):
  1. Google Cloud console → enable "Google Sheets API"
  2. IAM → Service Accounts → create → Keys → Add key → JSON
  3. Save the key as backend/google_credentials.json (or set GOOGLE_CREDENTIALS_FILE in .env)
  4. Open the sheet → Share → paste the service account's client_email → Editor
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any

from .settings import Settings

log = logging.getLogger("screener")

SCHEMA_VERSION = 1
META_TAB, LOG_TAB, UNIVERSE_TAB, PORTFOLIO_TAB, REPORT_TAB = "Run_Meta", "Run_Log", "Universe", "Portfolio", "Report"
# table tabs: tab name -> where the rows live in the (JSON-able) result
TABLES = {
    "Buy_Signals": ("signals",),
    "Equity_Curve": ("backtest", "equity_curve"),
    "Monthly_Returns": ("backtest", "monthly"),
    "Yearly": ("backtest", "yearly"),
    "Exit_Breakdown": ("backtest", "exit_breakdown"),
    "Per_Symbol": ("backtest", "per_symbol"),
}
META_KEYS = {  # Run_Meta key -> where it lives in the result
    "run_at": ("run_at",), "data_source": ("data_source",), "live_prices": ("live_prices",),
    "settings": ("settings",), "summary": ("backtest", "summary"), "portfolio": ("backtest", "portfolio"),
    "trust": ("backtest", "trust"), "report": ("backtest", "report"),
}
LEDGER_KEYS = ["sr", "symbol", "entry_date", "exit_date", "entry_price", "days_held", "bars_held", "cmp",
               "initial_sl", "tsl", "stop_loss", "target", "exit_price", "qty", "invested", "charges", "pnl",
               "ret_pct", "remarks", "status"]
LOG_HEADER = ["run_at", "data_source", "timeframe", "signals", "cagr_pct", "benchmark_cagr_pct",
              "max_drawdown_pct", "win_rate_pct", "profit_factor", "trades", "net_pnl", "trust_score"]


class StoreError(RuntimeError):
    pass


# ───────────────────────────────────────────────────────────── helpers
def _q(tab: str) -> str:
    return "'" + tab.replace("'", "''") + "'"


def _cell(v: Any) -> Any:
    if v is None:
        return ""
    if isinstance(v, float) and v != v:
        return ""
    if isinstance(v, (dict, list)):
        return json.dumps(v)
    return v


def _records_to_values(rows: list[dict], keys: list[str] | None = None, header: list[str] | None = None) -> list[list]:
    if not rows:
        return [header or keys or ["(no rows)"]]
    keys = keys or list(rows[0].keys())
    return [header or keys] + [[_cell(r.get(k)) for k in keys] for r in rows]


def _values_to_records(values: list[list], keys: list[str] | None = None) -> list[dict]:
    if not values or values[0] == ["(no rows)"]:
        return []
    keys = keys or [str(k) for k in values[0]]
    out = []
    for row in values[1:]:
        row = list(row) + [""] * (len(keys) - len(row))
        out.append({k: (None if v == "" else v) for k, v in zip(keys, row)})
    return out


def _get(d: dict, path: tuple):
    for p in path:
        d = d.get(p) if isinstance(d, dict) else None
    return d


def _put(d: dict, path: tuple, value):
    for p in path[:-1]:
        d = d.setdefault(p, {})
    d[path[-1]] = value


# ───────────────────────────────────────────────────────────── store
class SheetStore:
    def __init__(self, spreadsheet, sheet_id: str):
        self.sh = spreadsheet
        self.sheet_id = sheet_id

    @property
    def url(self) -> str:
        return f"https://docs.google.com/spreadsheets/d/{self.sheet_id}"

    # -- low level --------------------------------------------------------
    def _tabs(self) -> dict[str, Any]:
        return {ws.title: ws for ws in self.sh.worksheets()}

    def _read(self, tabs: list[str]) -> dict[str, list[list]]:
        if not tabs:
            return {}
        resp = self.sh.values_batch_get(
            [_q(t) for t in tabs], params={"valueRenderOption": "UNFORMATTED_VALUE"})
        out = {}
        for tab, vr in zip(tabs, resp.get("valueRanges", [])):
            out[tab] = vr.get("values", [])
        return out

    def _managed(self, existing: dict[str, Any]) -> set[str]:
        if META_TAB not in existing:
            return set()
        meta = self._meta_from_values(self._read([META_TAB])[META_TAB])
        return set(meta.get("managed_tabs") or [])

    @staticmethod
    def _meta_from_values(values: list[list]) -> dict:
        meta = {}
        for row in values[1:]:
            if len(row) >= 2 and row[0] != "":
                try:
                    meta[row[0]] = json.loads(row[1]) if isinstance(row[1], str) else row[1]
                except json.JSONDecodeError:
                    meta[row[0]] = row[1]
        return meta

    def _write_tabs(self, data: dict[str, list[list]], frozen: dict[str, int] | None = None,
                    extra_meta: dict | None = None):
        """Replace the contents of several app-owned tabs in ~4 API calls."""
        existing = self._tabs()
        managed = self._managed(existing)
        all_tabs = set(data) | {META_TAB}
        foreign = sorted(t for t in all_tabs if t in existing and t not in managed and t != META_TAB)
        if META_TAB in existing and not managed:
            foreign.insert(0, META_TAB)
        if foreign:
            raise StoreError(
                f"These tabs already exist in your sheet and were not created by this app: {', '.join(foreign)}. "
                "Rename or delete them so the app doesn't overwrite your data.")

        # Run_Meta: keep earlier keys (e.g. universe_refreshed), update the new ones
        meta = self._meta_from_values(self._read([META_TAB])[META_TAB]) if META_TAB in existing else {}
        meta.update(extra_meta or {})
        meta["managed_tabs"] = sorted(managed | all_tabs | {LOG_TAB})
        meta["schema_version"] = SCHEMA_VERSION
        data = {**data, META_TAB: [["key", "value"]] + [[k, json.dumps(v)] for k, v in meta.items()]}

        requests = []
        frozen = frozen or {}
        for tab, values in data.items():
            rows = len(values) + 20
            cols = max((len(r) for r in values), default=1) + 2
            if tab not in existing:
                requests.append({"addSheet": {"properties": {
                    "title": tab, "gridProperties": {"rowCount": rows, "columnCount": cols,
                                                     "frozenRowCount": frozen.get(tab, 1)}}}})
            else:
                ws = existing[tab]
                if ws.row_count < rows or ws.col_count < cols:
                    requests.append({"updateSheetProperties": {
                        "properties": {"sheetId": ws.id, "gridProperties": {
                            "rowCount": max(ws.row_count, rows), "columnCount": max(ws.col_count, cols)}},
                        "fields": "gridProperties(rowCount,columnCount)"}})
        if requests:
            self.sh.batch_update({"requests": requests})
        clear = [_q(t) for t in data if t in existing]
        if clear:
            self.sh.values_batch_clear(body={"ranges": clear})
        self.sh.values_batch_update(body={
            "valueInputOption": "RAW",
            "data": [{"range": f"{_q(t)}!A1", "values": v} for t, v in data.items()],
        })

    # -- runs -------------------------------------------------------------
    def save_run(self, result: dict) -> str:
        """`result` must already be JSON-able (report.to_jsonable)."""
        from .report import ledger_headers, portfolio_rows, fmt_stat

        bt = result["backtest"]
        settings = result["settings"]
        tabs: dict[str, list[list]] = {}

        # Portfolio: summary block, blank row, ledger with the tracking-sheet headers
        heads = ledger_headers(settings)
        ledger_header = [heads.get(k, k) for k in LEDGER_KEYS]
        pf_rows = [[k, v] for k, v in portfolio_rows(bt["portfolio"])]
        tabs[PORTFOLIO_TAB] = pf_rows + [[""]] + _records_to_values(bt["ledger"], LEDGER_KEYS, ledger_header)

        rep = [["Statistics", "All trades"]]
        for sec in bt["report"]:
            rep.append([sec["title"], sec["headline"]])
            rep += [[r["label"], fmt_stat(r)] for r in sec["rows"]]
            rep.append(["", ""])
        tabs[REPORT_TAB] = rep
        tabs["Trust_Check"] = _records_to_values(
            bt["trust"]["checks"] + [{"check": "VERDICT", "status": f"{bt['trust']['score']}/100",
                                      "detail": bt["trust"]["verdict"]}])
        for tab, path in TABLES.items():
            tabs[tab] = _records_to_values(_get(result, path) or [])

        meta = {key: _get(result, path) for key, path in META_KEYS.items()}
        self._write_tabs(tabs, frozen={PORTFOLIO_TAB: 0, REPORT_TAB: 1}, extra_meta=meta)
        self._log_run(result)
        log.info("[SHEET] saved run to %s", self.url)
        return self.url

    def _log_run(self, result: dict):
        bt, s = result["backtest"], result["settings"]
        m, pf = bt["summary"], bt["portfolio"]
        row = [result["run_at"], result["data_source"], s.get("timeframe"), len(result["signals"]),
               m.get("cagr_pct"), m.get("benchmark_cagr_pct"), m.get("max_drawdown_pct"), m.get("win_rate_pct"),
               m.get("profit_factor"), pf.get("total_trades"), pf.get("net_pnl"), bt["trust"]["score"]]
        self.append_rows(LOG_TAB, LOG_HEADER, [row])

    # -- append-only tables (Run_Log, Orders) ------------------------------
    def append_rows(self, tab: str, header: list[str], rows: list[list]):
        """Append rows to an app-owned log tab, creating it (with header) on first use."""
        if tab not in self._tabs():
            self._write_tabs({tab: [header]})
        self.sh.values_append(f"{_q(tab)}!A1", params={"valueInputOption": "RAW", "insertDataOption": "INSERT_ROWS"},
                              body={"values": [[_cell(v) for v in r] for r in rows]})

    def load_table(self, tab: str) -> list[dict]:
        if tab not in self._tabs():
            return []
        return _values_to_records(self._read([tab])[tab])

    def load_latest(self) -> dict | None:
        existing = self._tabs()
        if META_TAB not in existing or PORTFOLIO_TAB not in existing:
            return None
        names = [META_TAB, PORTFOLIO_TAB] + [t for t in TABLES if t in existing]
        got = self._read(names)
        meta = self._meta_from_values(got[META_TAB])
        if "run_at" not in meta:
            return None
        result: dict = {}
        for key, path in META_KEYS.items():
            _put(result, path, meta.get(key))
        pf_values = got[PORTFOLIO_TAB]
        start = next((i for i, r in enumerate(pf_values) if r and r[0] == "SR"), None)
        ledger = _values_to_records(pf_values[start:], LEDGER_KEYS) if start is not None else []
        _put(result, ("backtest", "ledger"), ledger)
        for tab, path in TABLES.items():
            _put(result, path, _values_to_records(got.get(tab, [])))
        result["sheet_url"] = self.url
        return result

    # -- universe ---------------------------------------------------------
    def load_universe(self) -> tuple[list[dict], str | None]:
        existing = self._tabs()
        if UNIVERSE_TAB not in existing:
            return [], None
        got = self._read([UNIVERSE_TAB] + ([META_TAB] if META_TAB in existing else []))
        meta = self._meta_from_values(got.get(META_TAB, []))
        return _values_to_records(got[UNIVERSE_TAB]), meta.get("universe_refreshed")

    def save_universe(self, rows: list[dict]):
        self._write_tabs({UNIVERSE_TAB: _records_to_values(rows)},
                         extra_meta={"universe_refreshed": datetime.now().isoformat(timespec="seconds")})


# ───────────────────────────────────────────────────────────── connection
_cache: dict[str, Any] = {}


def connect(s: Settings) -> SheetStore:
    """Open the spreadsheet with the service account. Raises StoreError with a fix-it message."""
    if not s.google_sheet_id:
        raise StoreError("google_sheet_id is empty in config.yaml")
    if not s.credentials_path.exists():
        raise StoreError(
            f"Google credentials not found at {s.credentials_path.name}. Create a service-account JSON key "
            "(see screener/store.py), save it there, and share the sheet with its client_email as Editor.")
    key = f"{s.credentials_path}:{s.google_sheet_id}"
    if key in _cache:
        return _cache[key]
    try:
        import gspread
        from google.oauth2.service_account import Credentials
    except ImportError as exc:
        raise StoreError("pip install gspread google-auth") from exc
    creds = Credentials.from_service_account_file(
        str(s.credentials_path), scopes=["https://www.googleapis.com/auth/spreadsheets"])
    try:
        sh = gspread.authorize(creds).open_by_key(s.google_sheet_id)
    except Exception as exc:
        email = getattr(creds, "service_account_email", "the service account")
        raise StoreError(f"Can't open the sheet ({exc.__class__.__name__}). Share it with {email} as Editor.") from exc
    store = SheetStore(sh, s.google_sheet_id)
    _cache[key] = store
    return store


def service_account_email(s: Settings) -> str | None:
    try:
        return json.loads(s.credentials_path.read_text()).get("client_email")
    except (OSError, json.JSONDecodeError):
        return None
