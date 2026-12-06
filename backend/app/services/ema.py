"""9/21 EMA crossover: live signal and backtest (screener/ema.py does the maths)."""
from __future__ import annotations

import json
import logging
import math
import threading
from datetime import date, timedelta
from typing import Any

from screener.constants import LOGGER_NAME
from screener.ema import INDICES, TIMEFRAMES, CandleSource, EmaBacktester, EmaSettings, EmaSignal
from screener.repositories import Repositories
from screener.settings import Settings
from screener.universe import Universe

from ..errors import AppError, Conflict, NotFound, Unauthorized, Unprocessable

log = logging.getLogger(LOGGER_NAME)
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
        try:
            warmup = _calendar_days(s.slow * 3, s.timeframe)
            fetch_from = (date.fromisoformat(s.start) - timedelta(days=warmup)).isoformat()
            df = self._candles(s, fetch_from, s.end)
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
