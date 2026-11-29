"""
FastAPI server for the React frontend.

  uvicorn api:app --reload --port 8000      (docs at http://localhost:8000/docs)

TradingAPI wires HTTP routes to the backend services:

  GET  /api/health                     GET  /api/settings
  POST /api/run                        screen + backtest; body = settings overrides
  GET  /api/results/latest             GET  /api/results/{run_id}       GET /api/runs
  GET  /api/storage/status             SQLite location and row counts
  GET  /api/upstox/status | login | callback        GET /api/quotes?symbols=A,B
  GET  /api/chart/{symbol}?tf=weekly|daily          candles + 52W high + trailing stop + trades
  GET  /api/orders                     order log + limits
  GET  /api/positions                  Upstox holdings + today's delivery buys
  POST /api/orders/preview             plan + guardrail checks + one-time confirm token (nothing placed)
  POST /api/orders/place               place exactly the previewed order — requires the confirm token
  GET  /api/broker/overview | orders | gtt | holdings | positions | trades
  POST /api/broker/sync                write Upstox's real status into our order log
  GET  /api/broker/tally               connection checks + reconcile our log with Upstox
"""
from __future__ import annotations

import logging
import threading
from typing import Any, Callable

import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from screener.broker import Broker, Reconciler
from screener.data import MarketData
from screener.db import Database
from screener.orders import OrderError, OrderService
from screener.pipeline import ScreenerPipeline
from screener.settings import Settings
from screener.strategy import BreakoutStrategy
from screener.universe import Universe
from screener.upstox import UpstoxClient

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S")


# ───────────────────────────────────────────── request bodies
class RunRequest(BaseModel):
    overrides: dict[str, Any] = {}


class PreviewRequest(BaseModel):
    action: str                     # BUY | SELL
    symbol: str
    qty: int | None = None
    price: float | None = None
    stop_loss: float | None = None
    target: float | None = None


class PlaceRequest(BaseModel):
    confirm_token: str


# ───────────────────────────────────────────── chart data
class ChartService:
    """Candles for one stock, drawn with the latest run's strategy settings."""

    def __init__(self, latest: dict | None):
        self.last = latest or {}

    def build(self, symbol: str, tf: str | None) -> dict:
        symbol = symbol.upper()
        last_settings = self.last.get("settings", {})
        # strategy settings of the latest run; data always comes from the current source (Upstox)
        skip = {"symbols", "upstox_connected", "end_date", "data_source", "allow_dummy_fallback"}
        overrides = {k: v for k, v in last_settings.items() if k not in skip}
        overrides["symbols"] = [symbol]
        try:
            s = Settings.load(overrides)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        stocks = Universe(s).stocks()
        if not stocks:
            raise HTTPException(404, f"{symbol} is not in NIFTY 100")
        try:
            df, source = MarketData(s).load(stocks)
        except RuntimeError as exc:
            raise HTTPException(503, str(exc))
        tf = tf if tf in ("weekly", "daily") else s.timeframe
        if tf != (last_settings.get("timeframe") or tf):
            s.lookback_bars = 52 if tf == "weekly" else 252  # keep "52 weeks" meaning when switching view
        s.timeframe = tf
        df = BreakoutStrategy(s).bars(df)
        df = df[df["Date"] >= df["Date"].max() - pd.Timedelta(days=365 * 12)]
        rows = list(df.itertuples(index=False))

        def t(d):
            return d.strftime("%Y-%m-%d")

        return {
            "symbol": symbol, "name": stocks[0].name, "source": source, "timeframe": tf, "trail_bars": s.trail_bars,
            "candles": [{"time": t(r.Date), "open": round(r.Open, 2), "high": round(r.High, 2), "low": round(r.Low, 2),
                         "close": round(r.Close, 2), "volume": float(r.Volume) if r.Volume == r.Volume else 0.0}
                        for r in rows],
            "high52": [{"time": t(r.Date), "value": round(r.Prior52WHigh, 2)} for r in rows if r.Prior52WHigh == r.Prior52WHigh],
            "trail": [{"time": t(r.Date), "value": round(r.TrailLow, 2)} for r in rows if r.TrailLow == r.TrailLow],
            "trades": [x for x in self.last.get("backtest", {}).get("ledger", []) if x.get("symbol") == symbol],
            "signal": next((x for x in self.last.get("signals", []) if x.get("symbol") == symbol), None),
        }


# ───────────────────────────────────────────── the API
class TradingAPI:
    FRONTEND_URL = "http://localhost:5173"

    def __init__(self):
        self.app = FastAPI(title="NIFTY 100 Breakout API", version="3.0.0")
        self.app.add_middleware(CORSMiddleware, allow_origins=[self.FRONTEND_URL, "http://127.0.0.1:5173"],
                                allow_methods=["*"], allow_headers=["*"])
        self._run_lock = threading.Lock()
        self._register()

    # ------------------------------------------------------------ helpers
    @staticmethod
    def settings() -> Settings:
        """Fresh per request, so config.yaml / token changes apply without a restart."""
        return Settings.load()

    def db(self) -> Database:
        return Database.open(self.settings().db_file)

    def broker(self) -> Broker:
        try:
            return Broker(self.settings())
        except RuntimeError as exc:  # not logged in
            raise HTTPException(401, str(exc))

    @staticmethod
    def upstox_call(fn: Callable[[], Any]) -> Any:
        try:
            return fn()
        except HTTPException:
            raise
        except Exception as exc:
            if getattr(exc, "status", None) == 401:
                raise HTTPException(401, "Upstox token expired — log in again (tokens expire ~3:30 AM IST)")
            raise HTTPException(502, f"Upstox error: {exc.__class__.__name__}: {str(getattr(exc, 'body', None) or exc)[:300]}")

    def _register(self):
        routes = [
            ("GET", "/api/health", self.health), ("GET", "/api/settings", self.get_settings),
            ("POST", "/api/run", self.run), ("GET", "/api/results/latest", self.latest),
            ("GET", "/api/runs", self.runs), ("GET", "/api/results/{run_id}", self.result_by_id),
            ("GET", "/api/storage/status", self.storage_status),
            ("GET", "/api/upstox/status", self.upstox_status), ("GET", "/api/upstox/login", self.upstox_login),
            ("GET", "/api/upstox/callback", self.upstox_callback), ("GET", "/api/quotes", self.quotes),
            ("GET", "/api/chart/{symbol}", self.chart),
            ("GET", "/api/orders", self.orders), ("GET", "/api/positions", self.positions),
            ("POST", "/api/orders/preview", self.order_preview), ("POST", "/api/orders/place", self.order_place),
            ("GET", "/api/broker/overview", self.broker_overview), ("GET", "/api/broker/orders", self.broker_orders),
            ("GET", "/api/broker/gtt", self.broker_gtt), ("GET", "/api/broker/holdings", self.broker_holdings),
            ("GET", "/api/broker/positions", self.broker_positions), ("GET", "/api/broker/trades", self.broker_trades),
            ("POST", "/api/broker/sync", self.broker_sync), ("GET", "/api/broker/tally", self.broker_tally),
        ]
        for method, path, handler in routes:
            self.app.add_api_route(path, handler, methods=[method])

    # ------------------------------------------------------------ runs & results
    def health(self):
        return {"status": "ok"}

    def get_settings(self):
        return self.settings().public_dict()

    def run(self, req: RunRequest):
        if not self._run_lock.acquire(blocking=False):
            raise HTTPException(409, "A run is already in progress")
        try:
            return ScreenerPipeline.from_overrides(req.overrides).run(verbose=False)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        except RuntimeError as exc:
            raise HTTPException(503, str(exc))
        except Exception as exc:
            logging.exception("run failed")
            raise HTTPException(500, f"Run failed: {exc.__class__.__name__}: {exc}")
        finally:
            self._run_lock.release()

    def latest(self):
        result = self.db().load_run()
        if not result:
            raise HTTPException(404, "No run saved yet")
        return result

    def runs(self, limit: int = 50):
        return self.db().list_runs(limit)

    def result_by_id(self, run_id: int):
        result = self.db().load_run(run_id)
        if not result:
            raise HTTPException(404, f"Run {run_id} not found")
        return result

    def storage_status(self):
        s = self.settings()
        return {"type": "sqlite", "connected": True, "keep_runs": s.keep_runs, **Database.open(s.db_file).stats()}

    def chart(self, symbol: str, tf: str | None = None):
        return ChartService(self.db().load_run()).build(symbol, tf)

    # ------------------------------------------------------------ upstox login & quotes
    def upstox_status(self):
        s = self.settings()
        status = {"configured": bool(s.upstox_api_key and s.upstox_api_secret), "connected": False}
        if s.has_upstox_token:
            try:
                status.update(connected=True, **UpstoxClient(s).profile())
            except Exception as exc:
                status["error"] = f"Token rejected ({exc.__class__.__name__}) — log in again"
        return status

    def upstox_login(self):
        try:
            return RedirectResponse(UpstoxClient(self.settings()).login_url())
        except RuntimeError as exc:
            raise HTTPException(400, str(exc))

    def upstox_callback(self, code: str = Query(...)):
        try:
            UpstoxClient(self.settings()).exchange_code(code)
        except Exception as exc:
            raise HTTPException(400, f"Upstox token exchange failed: {exc}")
        return RedirectResponse(f"{self.FRONTEND_URL}/?upstox=connected")

    def quotes(self, symbols: str):
        s = Settings.load({"symbols": symbols.split(",")})
        stocks = Universe(s).stocks()
        try:
            prices = UpstoxClient(s).ltp([x.upstox_key for x in stocks])
        except RuntimeError as exc:
            raise HTTPException(401, str(exc))
        return {x.symbol: prices.get(x.upstox_key) for x in stocks}

    # ------------------------------------------------------------ orders (never automatic)
    def orders(self):
        s = self.settings()
        return {"mode": "live", "limits": {
            "max_order_value": s.max_order_value, "max_orders_per_day": s.max_orders_per_day,
            "price_tolerance_pct": s.price_tolerance_pct, "duplicate_window_min": s.duplicate_window_min,
            "max_open_positions": s.max_open_positions}, "orders": OrderService(s).orders()}

    def positions(self):
        try:
            return {"mode": "live", "positions": self.upstox_call(lambda: OrderService(self.settings()).positions())}
        except RuntimeError as exc:
            raise HTTPException(400, str(exc))

    def order_preview(self, req: PreviewRequest):
        try:
            return OrderService(self.settings()).preview(req.action, req.symbol, req.qty, req.price, req.stop_loss, req.target)
        except (OrderError, RuntimeError) as exc:
            raise HTTPException(400, str(exc))

    def order_place(self, req: PlaceRequest):
        try:
            return OrderService(self.settings()).place(req.confirm_token)
        except OrderError as exc:
            raise HTTPException(400, str(exc))

    # ------------------------------------------------------------ broker (read-only)
    def broker_overview(self):
        return self.upstox_call(lambda: self.broker().overview())

    def broker_orders(self):
        return self.upstox_call(lambda: self.broker().order_book())

    def broker_gtt(self):
        return self.upstox_call(lambda: self.broker().gtt_orders())

    def broker_holdings(self):
        return self.upstox_call(lambda: self.broker().holdings())

    def broker_positions(self):
        return self.upstox_call(lambda: self.broker().positions())

    def broker_trades(self):
        return self.upstox_call(lambda: self.broker().trades())

    def broker_sync(self):
        return self.upstox_call(lambda: self.broker().sync_orders())

    def broker_tally(self):
        return self.upstox_call(lambda: Reconciler(self.broker()).tally())


app = TradingAPI().app
