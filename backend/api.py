"""
FastAPI server for the React frontend.

  uvicorn api:app --reload --port 8000      (docs at http://localhost:8000/docs)

GET  /api/health
GET  /api/settings             defaults from config.yaml (no secrets)
POST /api/run                  run screen + backtest; body = any settings to override
GET  /api/results/latest       latest run (read from the Google Sheet)
GET  /api/storage/status       is the Google Sheet connected?
GET  /api/upstox/status        is a valid token loaded?
GET  /api/upstox/login         redirect to Upstox login
GET  /api/upstox/callback      Upstox redirects here with ?code= ; saves token
GET  /api/quotes?symbols=A,B   live LTP from Upstox
GET  /api/orders               order log (Google Sheet "Orders" tab) + mode/limits
GET  /api/positions            live Upstox holdings, or paper positions from the order log
POST /api/orders/preview       plan + guardrail checks + one-time confirm token (no order placed)
POST /api/orders/place         place exactly the previewed order — requires the confirm token
GET  /api/chart/{symbol}       daily candles + 52W high + this stock's trades from the last run
"""
from __future__ import annotations

import json
import logging
import threading

import pandas as pd
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from screener.pipeline import run
from screener.data import load_prices
from screener.settings import load_settings
from screener.store import StoreError, connect, service_account_email
from screener.strategy import add_indicators, to_timeframe
from screener.universe import load_universe
from screener.upstox import UpstoxClient

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S")
FRONTEND_URL = "http://localhost:5173"

app = FastAPI(title="NIFTY 100 Breakout API", version="2.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[FRONTEND_URL, "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)
_run_lock = threading.Lock()


class RunRequest(BaseModel):
    overrides: dict[str, Any] = {}


_latest: dict[str, Any] = {}  # in-memory copy of the latest run; the sheet is the source of truth


def latest_result() -> dict | None:
    if "result" not in _latest:
        try:
            _latest["result"] = connect(load_settings()).load_latest()
        except StoreError as exc:
            logging.info("latest run not loaded from sheet: %s", exc)
            return None
    return _latest.get("result")


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/settings")
def settings():
    return load_settings().public_dict()


@app.post("/api/run")
def run_pipeline(req: RunRequest):
    if not _run_lock.acquire(blocking=False):
        raise HTTPException(409, "A run is already in progress")
    try:
        result = run(req.overrides, verbose=False)
        _latest["result"] = result
        return result
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except RuntimeError as exc:
        raise HTTPException(503, str(exc))
    except Exception as exc:
        logging.exception("run failed")
        raise HTTPException(500, f"Run failed: {exc.__class__.__name__}: {exc}")
    finally:
        _run_lock.release()


@app.get("/api/results/latest")
def latest():
    result = latest_result()
    if not result:
        raise HTTPException(404, "No run saved yet")
    return result


@app.get("/api/storage/status")
def storage_status():
    s = load_settings()
    status = {"sheet_url": f"https://docs.google.com/spreadsheets/d/{s.google_sheet_id}" if s.google_sheet_id else None,
              "save_to_sheet": s.save_to_sheet, "service_account": service_account_email(s), "connected": False}
    try:
        connect(s)
        status["connected"] = True
    except StoreError as exc:
        status["error"] = str(exc)
    return status


@app.get("/api/upstox/status")
def upstox_status():
    s = load_settings()
    status = {"configured": bool(s.upstox_api_key and s.upstox_api_secret), "connected": False}
    if s.has_upstox_token:
        try:
            status.update(connected=True, **UpstoxClient(s).profile())
        except Exception as exc:
            status["error"] = f"Token rejected ({exc.__class__.__name__}) — log in again"
    return status


@app.get("/api/upstox/login")
def upstox_login():
    try:
        return RedirectResponse(UpstoxClient(load_settings()).login_url())
    except RuntimeError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/upstox/callback")
def upstox_callback(code: str = Query(...)):
    try:
        UpstoxClient(load_settings()).exchange_code(code)
    except Exception as exc:
        raise HTTPException(400, f"Upstox token exchange failed: {exc}")
    return RedirectResponse(f"{FRONTEND_URL}/?upstox=connected")


@app.get("/api/quotes")
def quotes(symbols: str):
    s = load_settings({"symbols": symbols.split(",")})
    stocks = load_universe(s)
    try:
        prices = UpstoxClient(s).ltp([x.upstox_key for x in stocks])
    except RuntimeError as exc:
        raise HTTPException(401, str(exc))
    return {x.symbol: prices.get(x.upstox_key) for x in stocks}


@app.get("/api/chart/{symbol}")
def chart(symbol: str, tf: str | None = None):
    """Candles for one stock, using the same data source and settings as the last run."""
    symbol = symbol.upper()
    last = latest_result() or {}
    overrides = {k: v for k, v in last.get("settings", {}).items() if k not in ("symbols", "upstox_connected", "end_date")}
    if last.get("data_source"):
        overrides["data_source"] = last["data_source"]
    overrides["symbols"] = [symbol]
    s = load_settings(overrides)
    stocks = load_universe(s)
    if not stocks:
        raise HTTPException(404, f"{symbol} is not in NIFTY 100")
    try:
        df, source = load_prices(s, stocks)
    except RuntimeError as exc:
        raise HTTPException(503, str(exc))
    tf = tf if tf in ("weekly", "daily") else s.timeframe
    s.timeframe = tf
    if tf != (last.get("settings", {}).get("timeframe") or tf):
        s.lookback_bars = 52 if tf == "weekly" else 252  # keep "52 weeks" meaning when switching view
    df = add_indicators(to_timeframe(df, tf), s)
    df = df[df["Date"] >= df["Date"].max() - pd.Timedelta(days=365 * 12)]

    def t(d):
        return d.strftime("%Y-%m-%d")

    candles = [{"time": t(r.Date), "open": round(r.Open, 2), "high": round(r.High, 2), "low": round(r.Low, 2),
                "close": round(r.Close, 2), "volume": float(r.Volume) if r.Volume == r.Volume else 0.0}
               for r in df.itertuples(index=False)]
    high52 = [{"time": t(r.Date), "value": round(r.Prior52WHigh, 2)}
              for r in df.itertuples(index=False) if r.Prior52WHigh == r.Prior52WHigh]
    trail = [{"time": t(r.Date), "value": round(r.TrailLow, 2)}
             for r in df.itertuples(index=False) if r.TrailLow == r.TrailLow]
    trades = [x for x in last.get("backtest", {}).get("ledger", []) if x.get("symbol") == symbol]
    signal = next((x for x in last.get("signals", []) if x.get("symbol") == symbol), None)
    return {"symbol": symbol, "name": stocks[0].name, "source": source, "candles": candles,
            "high52": high52, "trail": trail, "trail_bars": s.trail_bars, "timeframe": tf,
            "trades": trades, "signal": signal}


# ───────────────────────────────────────────── orders (never automatic)
class PreviewRequest(BaseModel):
    action: str                     # BUY | SELL
    symbol: str
    qty: int | None = None
    price: float | None = None
    stop_loss: float | None = None
    target: float | None = None


class PlaceRequest(BaseModel):
    confirm_token: str


def _orders():
    from screener.orders import OrderService

    return OrderService(load_settings())


@app.get("/api/orders")
def orders():
    svc = _orders()
    s = svc.s
    return {"mode": s.trading_mode, "limits": {
        "max_order_value": s.max_order_value, "max_orders_per_day": s.max_orders_per_day,
        "price_tolerance_pct": s.price_tolerance_pct, "duplicate_window_min": s.duplicate_window_min,
        "max_open_positions": s.max_open_positions}, "saved_to_sheet": svc.store is not None,
        "orders": svc.orders()}


@app.get("/api/positions")
def positions():
    from screener.orders import OrderError

    try:
        return {"mode": load_settings().trading_mode, "positions": _orders().positions()}
    except (OrderError, RuntimeError) as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/orders/preview")
def order_preview(req: PreviewRequest):
    from screener.orders import OrderError

    try:
        return _orders().preview(req.action, req.symbol, req.qty, req.price, req.stop_loss, req.target)
    except (OrderError, RuntimeError) as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/orders/place")
def order_place(req: PlaceRequest):
    from screener.orders import OrderError

    try:
        return _orders().place(req.confirm_token)
    except OrderError as exc:
        raise HTTPException(400, str(exc))
