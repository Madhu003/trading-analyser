"""Intraday autopilot (day plans) and the index stock lists used to pick what it trades."""
from __future__ import annotations

import logging
import os
import time
from threading import Lock
from typing import Any

from screener.autopilot import AutoPilot
from screener.constants import LOGGER_NAME, Env
from screener.indices import IndexLists
from screener.orders import OrderError
from screener.repositories import Repositories
from screener.settings import Settings

from ..config import AppConfig
from ..errors import NotFound, Unprocessable

log = logging.getLogger(LOGGER_NAME)


class AutoPilotService:
    def __init__(self, settings: Settings, repos: Repositories):
        self.settings, self.repos = settings, repos

    def _pilot(self) -> AutoPilot:
        return AutoPilot(self.settings, self.repos)

    def status(self) -> dict[str, Any]:
        return self._pilot().status()

    def preview(self, raw: dict[str, Any]) -> dict[str, Any]:
        try:
            return self._pilot().preview(raw)
        except (ValueError, OrderError) as exc:
            raise Unprocessable(str(exc))

    def arm(self, token: str) -> dict[str, Any]:
        try:
            return self._pilot().arm(token)
        except (ValueError, OrderError) as exc:
            raise Unprocessable(str(exc))

    def pause(self, plan_id: int, paused: bool) -> dict[str, Any]:
        try:
            return self._pilot().pause(plan_id, paused)
        except OrderError as exc:
            raise Unprocessable(str(exc))

    def stop(self, plan_id: int) -> dict[str, Any]:
        try:
            return self._pilot().stop(plan_id)
        except OrderError as exc:
            raise Unprocessable(str(exc))

    def events(self, plan_id: int) -> dict[str, Any]:
        if not self.repos.plans.get(plan_id):
            raise NotFound("Plan not found")
        return {"events": self.repos.plans.events(plan_id), "positions": self.repos.options.all(plan_id=plan_id)}


class IndexService:
    def __init__(self, repos: Repositories):
        self.lists = IndexLists(repos)

    def catalogue(self) -> dict[str, Any]:
        from screener.ema import INDICES

        return {"lists": IndexLists.catalogue(), "indices": INDICES}

    def members(self, index_id: str) -> dict[str, Any]:
        try:
            return {"id": index_id, "stocks": self.lists.members(index_id)}
        except KeyError:
            raise NotFound(f"Unknown index list {index_id}")
        except RuntimeError as exc:
            raise Unprocessable(str(exc))


class AutoPilotScheduler:
    """Background thread in the API process: runs armed day plans every 30 seconds."""

    INTERVAL = 30
    _started = False
    _lock = Lock()

    @classmethod
    def enabled(cls) -> bool:
        return os.getenv(Env.AUTOPILOT, "on").strip().lower() not in ("0", "off", "false", "no")

    @classmethod
    def start(cls, config: AppConfig) -> None:
        import threading

        if not cls.enabled():
            log.info("[AUTOPILOT] off in this process (AUTOPILOT=off)")
            return
        with cls._lock:
            if cls._started:
                return
            cls._started = True

        def notify(title: str, body: str) -> None:
            if not config.push_configured:
                return
            try:
                from .push import PushService

                PushService(Repositories.for_schema(None), config).send({"title": title, "body": body, "url": "/#/s/ema/autopilot"})
            except Exception as exc:
                log.info("[AUTOPILOT] push failed: %s", exc)

        def loop():
            log.info("[AUTOPILOT] scheduler on (every %ss)", cls.INTERVAL)
            while True:
                try:
                    settings = Settings.load()
                    repos = Repositories.for_schema(settings.db_schema)
                    if any(r["status"] in ("armed", "running", "paused") for r in repos.plans.recent(5)):
                        AutoPilot(settings, repos, notify=notify).tick()
                    from screener.weekly_pilot import PLAN_KEY, WeeklyPilot

                    if repos.kv.get(PLAN_KEY)[0]:
                        WeeklyPilot(settings, repos, notify=notify).tick()
                except Exception:
                    log.exception("[AUTOPILOT] tick failed")
                time.sleep(cls.INTERVAL)

        threading.Thread(target=loop, name="autopilot", daemon=True).start()


class WeeklyPlanService:
    """52-week breakout weekly plan: preview → confirm → it buys each week's fresh breakouts by itself."""

    def __init__(self, settings: Settings, repos: Repositories):
        from screener.weekly_pilot import WeeklyPilot

        self.pilot = WeeklyPilot(settings, repos)

    def _run(self, fn, *args):
        try:
            return fn(*args)
        except (ValueError, OrderError) as exc:
            raise Unprocessable(str(exc))

    def status(self) -> dict[str, Any]:
        return self.pilot.status()

    def preview(self, raw: dict[str, Any]) -> dict[str, Any]:
        return self._run(self.pilot.preview, raw)

    def arm(self, token: str) -> dict[str, Any]:
        return self._run(self.pilot.arm, token)

    def pause(self, paused: bool) -> dict[str, Any]:
        return self._run(self.pilot.pause, paused)

    def stop(self, sell_all: bool) -> dict[str, Any]:
        return self._run(self.pilot.stop, sell_all)
