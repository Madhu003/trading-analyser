"""9/21 EMA crossover: live signal and backtest (screener/ema.py does the maths)."""
from __future__ import annotations

import json
import logging
import math
import threading
import uuid
from datetime import date, datetime, timedelta
from typing import Any

from screener.constants import IST, LOGGER_NAME
from screener.ema import INDICES, TIMEFRAMES, CandleSource, EmaBacktester, EmaSettings, EmaSignal
from screener.repositories import Repositories
from screener.settings import Settings
from screener.universe import Universe

from ..errors import AppError, BadRequest, Conflict, NotFound, Unauthorized, Unprocessable

log = logging.getLogger(LOGGER_NAME)
CONFIGS_KEY = "ema_saved_configs"          # kv: configurations saved from backtests (JSON list)
MAX_CONFIGS = 50
LAST_BACKTEST_KEY = "ema_last_backtest"   # kv: the latest backtest result (JSON)
SESSION_MINUTES = 375                     # 9:15 – 15:30


def _bars_per_day(timeframe: str) -> float:
    tf = TIMEFRAMES[timeframe]
    if not tf["intraday"]:
        return 1
    return SESSION_MINUTES / (tf["interval"] * (60 if tf["unit"] == "hours" else 1))


def _calendar_days(bars: int, timeframe: str) -> int:
    """Calendar days that hold `bars` candles (weekends + holidays included)."""
    return int(math.ceil(bars / _bars_per_day(timeframe) * 7 / 5 * 1.15)) + 5


class EmaService:
    _lock = threading.Lock()   # one backtest at a time (Upstox rate limits)
    _lock_cfg = threading.Lock()
    _cancel = threading.Event()   # set by cancel_backtest(); the running backtest stops at the next stock / step

    def __init__(self, settings: Settings, repos: Repositories):
        self.settings, self.repos = settings, repos

    def options(self) -> dict[str, Any]:
        try:
            stocks = [{"key": s.upstox_key, "symbol": s.symbol, "name": s.name}
                      for s in Universe(self.settings, self.repos).stocks()]
        except Exception as exc:   # the universe download can fail; indices still work
            log.warning("[EMA] NIFTY 100 list unavailable: %s", exc)
            stocks = []
        return {"indices": INDICES, "stocks": stocks, "defaults": EmaSettings().to_dict(),
                "timeframes": [{"value": k, "label": v["label"], "intraday": v["intraday"]} for k, v in TIMEFRAMES.items()]}

    @staticmethod
    def _parse(raw: dict[str, Any] | None) -> EmaSettings:
        try:
            return EmaSettings.from_dict(raw)
        except (ValueError, TypeError) as exc:
            raise Unprocessable(str(exc))

    def _candles(self, s: EmaSettings, start: str, end: str):
        try:
            return CandleSource(self.settings).load(s.instrument_key, s.timeframe, start, end)
        except RuntimeError as exc:   # not connected to Upstox today
            raise Unauthorized(str(exc))
        except Exception as exc:
            log.exception("[EMA] candle download failed")
            raise AppError(f"Couldn't get candles from Upstox: {exc.__class__.__name__}: {exc}")

    def signal(self, raw: dict[str, Any] | None) -> dict:
        s = self._parse(raw)
        days = _calendar_days(max(400, s.slow * 4), s.timeframe)
        df = self._candles(s, (date.today() - timedelta(days=days)).isoformat(), date.today().isoformat())
        try:
            return EmaSignal(s).evaluate(df)
        except ValueError as exc:
            raise Unprocessable(str(exc))

    def backtest(self, raw: dict[str, Any] | None) -> dict:
        s = self._parse(raw)
        if s.start > s.end:
            raise Unprocessable("backtest_start is after backtest_end")
        if not self._lock.acquire(blocking=False):
            raise Conflict("An EMA backtest is already running")
        self._cancel.clear()
        try:
            warmup = _calendar_days(s.slow * 3, s.timeframe)
            fetch_from = (date.fromisoformat(s.start) - timedelta(days=warmup)).isoformat()
            df = self._candles(s, fetch_from, s.end)
            if self._cancel.is_set():
                raise BadRequest("Backtest cancelled")
            try:
                result = EmaBacktester(s).run(df)
            except ValueError as exc:
                raise Unprocessable(str(exc))
        finally:
            self._lock.release()
        try:
            self.repos.kv.set(LAST_BACKTEST_KEY, json.dumps(result))
        except Exception as exc:   # still return the result when saving fails
            log.warning("[EMA] couldn't save the backtest: %s", exc)
            result["storage_error"] = str(exc)
        return result

    def cancel_backtest(self) -> dict:
        """Stop the EMA backtest that is running (it ends at the next stock / step). Nothing else is affected."""
        running = self._lock.locked()
        if running:
            self._cancel.set()
        return {"cancelled": running}

    # ---------------------------------------------------------------- saved configurations (backtest -> autopilot)
    def configs(self) -> list[dict]:
        value, _ = self.repos.kv.get(CONFIGS_KEY)
        try:
            data = json.loads(value) if value else []
        except ValueError:
            data = []
        return data if isinstance(data, list) else []

    def save_config(self, body: dict[str, Any]) -> list[dict]:
        """Keep a backtest's settings, its stocks and its headline results under a name (same name = replaced)."""
        name = str(body.get("name") or "").strip()[:60]
        if not name:
            raise Unprocessable("give the configuration a name")
        s = self._parse(body.get("settings"))
        stocks = [{"key": str(x["key"]), "symbol": str(x.get("symbol") or x["key"])}
                  for x in (body.get("stocks") or []) if isinstance(x, dict) and x.get("key")][:500]
        if not stocks:
            stocks = [{"key": s.instrument_key, "symbol": s.symbol}]
        item = {"id": uuid.uuid4().hex[:10], "name": name, "settings": s.to_dict(), "stocks": stocks,
                "results": body.get("results") if isinstance(body.get("results"), dict) else {},
                "saved_at": datetime.now(IST).isoformat(timespec="seconds")}
        with self._lock_cfg:
            items = [c for c in self.configs() if c.get("name") != name]
            items.insert(0, item)
            self.repos.kv.set(CONFIGS_KEY, json.dumps(items[:MAX_CONFIGS]))
        return items[:MAX_CONFIGS]

    def delete_config(self, config_id: str) -> list[dict]:
        with self._lock_cfg:
            items = [c for c in self.configs() if c.get("id") != config_id]
            self.repos.kv.set(CONFIGS_KEY, json.dumps(items))
        return items

    # ---------------------------------------------------------------- a whole list at once
    MAX_SCAN = 150

    def scan(self, body: dict[str, Any]) -> dict:
        """The signal ("signal") or a backtest ("backtest") of every stock in a list, one row each. Nothing is ordered or saved."""
        from concurrent.futures import ThreadPoolExecutor

        kind = str(body.get("kind") or "signal")
        if kind not in ("signal", "backtest"):
            raise Unprocessable("kind must be signal or backtest")
        stocks = [x for x in (body.get("stocks") or []) if isinstance(x, dict) and x.get("key")]
        if not stocks:
            raise Unprocessable("no stocks to scan")
        if len(stocks) > self.MAX_SCAN:
            raise Unprocessable(f"scan at most {self.MAX_SCAN} stocks at a time")
        base = dict(body.get("settings") or {})
        if kind == "backtest" and not self._lock.acquire(blocking=False):
            raise Conflict("An EMA backtest is already running")
        if kind == "backtest":
            self._cancel.clear()

        def one(x: dict[str, Any]) -> dict[str, Any]:
            raw = {**base, "instrument_key": x["key"], "symbol": x.get("symbol") or x["key"]}
            row: dict[str, Any] = {"key": x["key"], "symbol": raw["symbol"]}
            if kind == "backtest" and self._cancel.is_set():
                row["error"] = "cancelled"
                return row
            try:
                if kind == "signal":
                    r = self.signal(raw)
                    row.update({k: r.get(k) for k in ("action", "trend", "fresh_cross", "gap_pct", "last_price", "bar_time")})
                else:
                    s = self._parse(raw)
                    if s.start > s.end:
                        raise Unprocessable("backtest_start is after backtest_end")
                    fetch_from = (date.fromisoformat(s.start) - timedelta(days=_calendar_days(s.slow * 3, s.timeframe))).isoformat()
                    m = EmaBacktester(s).run(self._candles(s, fetch_from, s.end))["summary"]
                    row.update({k: m.get(k) for k in ("trades", "wins", "losses", "win_rate_pct", "net_pnl", "return_pct", "max_drawdown_pct",
                                                       "profit_factor", "benchmark_return_pct")})
            except Unauthorized:
                raise
            except (AppError, ValueError) as exc:
                row["error"] = getattr(exc, "detail", None) or str(exc)
            return row

        try:
            with ThreadPoolExecutor(max_workers=4) as pool:
                rows = list(pool.map(one, stocks))
        finally:
            if kind == "backtest":
                self._lock.release()
        if kind == "backtest" and self._cancel.is_set():
            raise BadRequest("Backtest cancelled")
        ok = [r for r in rows if "error" not in r]
        out: dict[str, Any] = {"kind": kind, "settings": self._parse({**base, "instrument_key": stocks[0]["key"]}).to_dict(),
                               "rows": rows, "failed": len(rows) - len(ok)}
        if kind == "backtest":
            out["totals"] = {"stocks": len(ok), "trades": sum(r["trades"] for r in ok), "net_pnl": round(sum(r["net_pnl"] for r in ok), 2),
                             "profitable": sum(1 for r in ok if r["net_pnl"] > 0)}
        return out

    # ---------------------------------------------------------------- options (real orders, always confirmed)
    def _options(self):
        from screener.options import OptionOrderService

        return OptionOrderService(self.settings)

    def option_preview(self, body: dict[str, Any]) -> dict:
        from screener.orders import OrderError

        signal = self.signal(body.get("settings") or {})
        try:
            pv = self._options().preview_buy(signal, lots=body.get("lots") or 1, expiry=body.get("expiry") or "nearest",
                                             offset=body.get("offset") or 0, product=body.get("product") or "I",
                                             option_type=body.get("option_type") or None)
        except OrderError as exc:
            raise Unprocessable(str(exc))
        except RuntimeError as exc:
            raise Unauthorized(str(exc))
        pv["signal"] = {k: v for k, v in signal.items() if k != "candles"}
        return pv

    def equity_preview(self, body: dict[str, Any]) -> dict:
        """Intraday share buy of a stock from its EMA signal (preview + confirm token; nothing placed)."""
        from screener.orders import OrderError

        signal = self.signal(body.get("settings") or {})
        try:
            pv = self._options().preview_equity_buy(signal, qty=int(body.get("qty") or 0))
        except OrderError as exc:
            raise Unprocessable(str(exc))
        except RuntimeError as exc:
            raise Unauthorized(str(exc))
        pv["signal"] = {k: v for k, v in signal.items() if k != "candles"}
        return pv

    def option_exit_preview(self, position_id: int) -> dict:
        from screener.orders import OrderError

        try:
            return self._options().preview_exit(position_id)
        except OrderError as exc:
            raise Unprocessable(str(exc))
        except RuntimeError as exc:
            raise Unauthorized(str(exc))

    def option_place(self, token: str) -> dict:
        from screener.orders import OrderError

        try:
            return self._options().place(token)
        except OrderError as exc:
            raise Unprocessable(str(exc))

    def option_positions(self) -> dict:
        rows = self._options().positions(sync=self.settings.has_upstox_token)
        return {"positions": rows, "limits": {"max_option_order_value": self.settings.max_option_order_value,
                                              "max_option_lots": self.settings.max_option_lots}}

    def last_backtest(self) -> dict:
        value, _ = self.repos.kv.get(LAST_BACKTEST_KEY)
        if not value:
            raise NotFound("No EMA backtest yet")
        return json.loads(value)
