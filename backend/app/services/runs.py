"""Run the screen + backtest, and read saved runs."""
from __future__ import annotations

import logging
import threading
from typing import Any

from screener.constants import LOGGER_NAME
from screener.pipeline import ScreenerPipeline
from screener.repositories import RunRepository

from ..errors import AppError, Conflict, NotFound, Unavailable, Unprocessable

log = logging.getLogger(LOGGER_NAME)


class RunService:
    _lock = threading.Lock()   # one run at a time across all requests

    def __init__(self, runs: RunRepository):
        self.runs = runs

    def run(self, overrides: dict[str, Any]) -> dict:
        if not self._lock.acquire(blocking=False):
            raise Conflict("A run is already in progress")
        try:
            return ScreenerPipeline.from_overrides(overrides).run(verbose=False)
        except ValueError as exc:
            raise Unprocessable(str(exc))
        except RuntimeError as exc:
            raise Unavailable(str(exc))
        except Exception as exc:
            log.exception("run failed")
            raise AppError(f"Run failed: {exc.__class__.__name__}: {exc}")
        finally:
            self._lock.release()

    def latest(self) -> dict:
        result = self.runs.latest()
        if not result:
            raise NotFound("No run saved yet")
        return result

    def get(self, run_id: int) -> dict:
        result = self.runs.get(run_id)
        if not result:
            raise NotFound(f"Run {run_id} not found")
        return result

    def history(self, limit: int) -> list[dict]:
        return self.runs.list(limit)
