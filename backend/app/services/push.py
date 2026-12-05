"""Web push: subscriptions, sending, and the morning "connect Upstox" reminder."""
from __future__ import annotations

import json
import logging
import time
from datetime import date, datetime
from threading import Lock
from typing import Any

import requests

from screener.constants import IST, LOGGER_NAME
from screener.repositories import Repositories
from screener.settings import TokenStore

from ..config import AppConfig
from ..errors import BadRequest, Unavailable

log = logging.getLogger(LOGGER_NAME)

HOLIDAYS_URL = "https://api.upstox.com/v2/market/holidays"   # public: works before the daily login
REMINDER_KEY = "push_reminder:{slot}"                         # kv: last date this slot's reminder went out
GONE = (404, 410)                                             # push service says the subscription is dead


def vapid_keys() -> tuple[str, str]:
    """(public, private) — base64url, the format browsers and pywebpush expect."""
    import base64

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()   # noqa: E731
    key = ec.generate_private_key(ec.SECP256R1())
    private = key.private_numbers().private_value.to_bytes(32, "big")
    public = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return b64(public), b64(private)


class MarketCalendar:
    """NSE trading days: weekdays that aren't on Upstox's holiday list (cached for the day)."""

    _cache: dict[int, tuple[float, set[str]]] = {}
    _lock = Lock()

    @classmethod
    def holidays(cls, year: int) -> set[str]:
        with cls._lock:
            hit = cls._cache.get(year)
            if hit and time.time() - hit[0] < 12 * 3600:
                return hit[1]
        r = requests.get(HOLIDAYS_URL, timeout=10)
        r.raise_for_status()
        days = {h["date"] for h in r.json().get("data", [])
                if h.get("holiday_type") == "TRADING_HOLIDAY" and "NSE" in (h.get("closed_exchanges") or [])}
        with cls._lock:
            cls._cache[year] = (time.time(), days)
        return days

    @classmethod
    def is_trading_day(cls, d: date) -> bool:
        if d.weekday() >= 5:
            return False
        try:
            return d.isoformat() not in cls.holidays(d.year)
        except Exception as exc:   # can't tell: remind anyway (a needless reminder beats a missed one)
            log.warning("[PUSH] holiday list unavailable (%s) — treating %s as a trading day", exc, d)
            return True


class PushService:
    def __init__(self, repos: Repositories, config: AppConfig):
        self.repos, self.config = repos, config

    # ---------------------------------------------------------------- subscriptions
    def info(self, email: str) -> dict[str, Any]:
        return {"configured": self.config.push_configured, "public_key": self.config.vapid_public_key or None,
                "reminders": self.config.push_reminders, "reminder_times": list(self.config.push_reminder_times),
                "devices": [{"endpoint": s["endpoint"], "user_agent": s["user_agent"], "created_at": s["created_at"],
                             "last_sent_at": s["last_sent_at"]} for s in self.repos.push.all(email)]}

    def subscribe(self, sub: dict[str, Any], email: str, user_agent: str) -> dict[str, Any]:
        keys = sub.get("keys") or {}
        endpoint = str(sub.get("endpoint") or "")
        if not endpoint.startswith("https://") or not keys.get("p256dh") or not keys.get("auth"):
            raise BadRequest("Not a valid push subscription")
        self.repos.push.upsert(endpoint, keys["p256dh"], keys["auth"], email, user_agent[:300])
        return self.info(email)

    def unsubscribe(self, endpoint: str, email: str) -> dict[str, Any]:
        self.repos.push.delete(endpoint)
        return self.info(email)

    # ---------------------------------------------------------------- sending
    def send(self, payload: dict[str, Any], email: str | None = None) -> dict[str, int]:
        """Send to every subscription (or one user's). Dead subscriptions are deleted."""
        if not self.config.push_configured:
            raise Unavailable("Push isn't configured on the server: run `python main.py vapid` and restart")
        from pywebpush import WebPushException, webpush

        sent = failed = removed = 0
        for s in self.repos.push.all(email):
            try:
                webpush({"endpoint": s["endpoint"], "keys": {"p256dh": s["p256dh"], "auth": s["auth"]}},
                        json.dumps(payload), vapid_private_key=self.config.vapid_private_key,
                        vapid_claims={"sub": self.config.push_subject}, ttl=3600, timeout=10)
                self.repos.push.mark_sent(s["endpoint"])
                sent += 1
            except WebPushException as exc:
                status = getattr(exc.response, "status_code", None)
                if status in GONE:
                    self.repos.push.delete(s["endpoint"])
                    removed += 1
                else:
                    failed += 1
                    log.warning("[PUSH] send failed (%s): %s", status, str(exc)[:200])
            except Exception as exc:
                failed += 1
                log.warning("[PUSH] send failed: %s", exc)
        return {"sent": sent, "failed": failed, "removed": removed}

    def test(self, email: str) -> dict[str, int]:
        result = self.send({"title": "Test notification", "body": "Push notifications work on this device.",
                            "url": "/", "tag": "test"}, email)
        if not (result["sent"] or result["failed"] or result["removed"]):
            raise BadRequest("This account has no device with notifications switched on")
        return result

    def login_reminder_payload(self) -> dict[str, Any]:
        return {"title": "Connect Upstox for today",
                "body": "Market opens at 9:15. Tap to log in to Upstox so the app has today's access token.",
                "url": "/?action=connect-upstox", "tag": "upstox-login", "requireInteraction": True}

    # ---------------------------------------------------------------- morning reminder
    def reminder_due(self, now: datetime) -> str | None:
        """The reminder slot ("09:00") due now, or None. Each slot fires in a 20-minute window."""
        for slot in self.config.push_reminder_times:
            try:
                h, m = (int(x) for x in slot.split(":"))
            except ValueError:
                continue
            start = now.replace(hour=h, minute=m, second=0, microsecond=0)
            if 0 <= (now - start).total_seconds() < 20 * 60:
                return slot
        return None

    def morning_check(self, now: datetime | None = None) -> str:
        """Called every minute by the scheduler. Returns what it did (for logs and tests)."""
        now = now or datetime.now(IST)
        slot = self.reminder_due(now)
        if not slot:
            return "not due"
        if not MarketCalendar.is_trading_day(now.date()):
            return "market closed today"
        if TokenStore(self.repos.db.schema).read():
            return "already connected"
        # claim this slot for today in the database: only one process / server sends it
        if not self.repos.kv.claim(REMINDER_KEY.format(slot=slot), now.date().isoformat()):
            return "already sent"
        result = self.send(self.login_reminder_payload())
        log.info("[PUSH] morning reminder %s: %s", slot, result)
        return f"sent {result}"


class ReminderScheduler:
    """Background thread in the API process: checks every minute whether a morning reminder is due."""

    _started = False
    _lock = Lock()

    @classmethod
    def start(cls, config: AppConfig) -> None:
        import threading

        with cls._lock:
            if cls._started:
                return
            cls._started = True

        def loop():
            log.info("[PUSH] morning reminders on at %s IST (trading days)", ", ".join(config.push_reminder_times))
            while True:
                try:
                    PushService(Repositories.for_schema(None), config).morning_check()
                except Exception:
                    log.exception("[PUSH] reminder check failed")
                time.sleep(60)

        threading.Thread(target=loop, name="push-reminders", daemon=True).start()
