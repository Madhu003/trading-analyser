"""
Morning reminder logic (no network, no database): when it fires and when it stays quiet.
Run:  .venv/bin/python -m tests.test_push
"""
from __future__ import annotations

from datetime import datetime

import app.services.push as push
from app.config import AppConfig
from screener.constants import IST


class FakeKv:
    def __init__(self):
        self.data = {}

    def claim(self, key, value):
        if self.data.get(key) == value:
            return False
        self.data[key] = value
        return True


class FakeRepos:
    class db:
        schema = "trading"

    def __init__(self):
        self.kv = FakeKv()


def main():
    cfg = AppConfig(vapid_public_key="pub", vapid_private_key="priv", push_reminders=True,
                    push_reminder_times=("09:00", "09:20"))
    svc = push.PushService(FakeRepos(), cfg)
    sent = []
    svc.send = lambda payload, email=None: sent.append(payload) or {"sent": 1, "failed": 0, "removed": 0}
    connected = {"token": ""}
    push.TokenStore = lambda schema: type("T", (), {"read": lambda self: connected["token"]})()
    push.MarketCalendar.holidays = classmethod(lambda cls, year: {"2026-12-25"})

    at = lambda *a: datetime(*a, tzinfo=IST)   # noqa: E731
    assert svc.morning_check(at(2026, 12, 7, 8, 59)) == "not due"
    assert svc.morning_check(at(2026, 12, 7, 9, 0)).startswith("sent")
    assert svc.morning_check(at(2026, 12, 7, 9, 1)) == "already sent", "sent twice in one slot"
    assert svc.morning_check(at(2026, 12, 7, 9, 20)).startswith("sent"), "second slot"
    assert svc.morning_check(at(2026, 12, 7, 9, 45)) == "not due"
    assert svc.morning_check(at(2026, 12, 5, 9, 0)) == "market closed today", "Saturday"
    assert svc.morning_check(at(2026, 12, 25, 9, 0)) == "market closed today", "holiday"
    connected["token"] = "abc"
    assert svc.morning_check(at(2026, 12, 8, 9, 0)) == "already connected"
    connected["token"] = ""
    assert svc.morning_check(at(2026, 12, 8, 9, 5)).startswith("sent"), "next day"
    assert len(sent) == 3 and sent[0]["url"] == "/?action=connect-upstox"
    print("morning reminder OK: due window, once per slot, weekends, holidays, already connected")

    public, private = push.vapid_keys()
    assert len(public) == 87 and len(private) == 43
    print("vapid keys OK")
    print("push tests passed")


if __name__ == "__main__":
    main()


def test_push_suite():
    """The original end-to-end checks of this file, run by pytest."""
    main()
