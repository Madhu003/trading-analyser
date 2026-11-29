"""
Google Sheets export (gspread + google-auth service account).

One-time setup:
  1. Google Cloud console -> enable "Google Sheets API" and "Google Drive API"
  2. Create a Service Account -> Keys -> Add key -> JSON -> save as
     backend/google_credentials.json (path configurable via GOOGLE_CREDENTIALS_FILE)
  3. Open your sheet -> Share -> paste the service-account email -> Editor
  4. config.json: "GOOGLE_SHEET_WRITE": true

Each run rewrites these tabs: Buy_Signals, Summary, Trust_Check, Trades,
Open_Positions, Yearly, Equity_Curve, Settings, and appends one row to Run_Log
(so the sheet keeps a history of every run).
"""
from __future__ import annotations

import logging
from datetime import datetime

import pandas as pd

from .settings import Settings

log = logging.getLogger("screener")


def _rows(df: pd.DataFrame) -> list[list]:
    df = df.copy()
    for col in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[col]):
            df[col] = df[col].dt.strftime("%Y-%m-%d")
    df = df.astype(object).where(df.notna(), "")
    return [list(df.columns)] + df.values.tolist()


def push_to_sheets(result: dict, s: Settings) -> str | None:
    if not s.google_sheet_id:
        log.warning("[SHEETS] GOOGLE_SHEET_ID empty — skipped")
        return None
    if not s.credentials_path.exists():
        log.warning("[SHEETS] credentials not found at %s — see screener/sheets.py for setup", s.credentials_path)
        return None
    try:
        import gspread
        from google.oauth2.service_account import Credentials
    except ImportError:
        log.warning("[SHEETS] pip install gspread google-auth")
        return None

    creds = Credentials.from_service_account_file(
        str(s.credentials_path),
        scopes=["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"],
    )
    sh = gspread.authorize(creds).open_by_key(s.google_sheet_id)

    def write(tab: str, df: pd.DataFrame):
        values = _rows(df) if not df.empty else [["(no rows)"]]
        try:
            ws = sh.worksheet(tab)
            ws.clear()
        except gspread.WorksheetNotFound:
            ws = sh.add_worksheet(title=tab, rows=len(values) + 10, cols=max(len(values[0]), 5) + 2)
        if ws.row_count < len(values):
            ws.add_rows(len(values) - ws.row_count + 10)
        ws.update(values, "A1", value_input_option="USER_ENTERED")
        log.info("[SHEETS] wrote %s (%d rows)", tab, len(values) - 1)

    bt = result["backtest"]
    summary = bt["summary"]
    trust = bt["trust"]
    write("Buy_Signals", result["signals"])
    write("Summary", pd.DataFrame(summary.items(), columns=["metric", "value"]))
    write("Trust_Check", pd.DataFrame(trust["checks"]
                                      + [{"check": "VERDICT", "status": f"{trust['score']}/100", "detail": trust["verdict"]}]))
    write("Trades", bt["trades"])
    write("Open_Positions", bt["open_positions"])
    write("Yearly", bt["yearly"])
    curve = bt["equity_curve"][["date", "equity", "benchmark", "invested_pct"]].round(2)
    write("Equity_Curve", curve)
    write("Settings", pd.DataFrame(result["settings"].items(), columns=["setting", "value"]).astype(str))

    # append-only history of runs
    header = ["run_at", "data_source", "signals_today", "cagr_pct", "benchmark_cagr_pct",
              "max_drawdown_pct", "win_rate_pct", "profit_factor", "closed_trades", "trust_score"]
    row = [datetime.now().strftime("%Y-%m-%d %H:%M"), result["data_source"], len(result["signals"]),
           summary["cagr_pct"], summary["benchmark_cagr_pct"], summary["max_drawdown_pct"],
           summary["win_rate_pct"], summary["profit_factor"] or "", summary["closed_trades"], trust["score"]]
    try:
        log_ws = sh.worksheet("Run_Log")
    except gspread.WorksheetNotFound:
        log_ws = sh.add_worksheet(title="Run_Log", rows=100, cols=len(header))
        log_ws.append_row(header)
    log_ws.append_row(row, value_input_option="USER_ENTERED")

    url = f"https://docs.google.com/spreadsheets/d/{s.google_sheet_id}"
    log.info("[SHEETS] done: %s", url)
    return url
