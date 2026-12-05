"""Environment-specific settings for the web app (values come from backend/.env)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field

from screener.constants import (DEFAULT_CORS_ORIGINS, DEFAULT_FRONTEND_URL, DEFAULT_LOG_LEVEL,
                                DEFAULT_PUSH_REMINDER_TIMES, Env)
from screener.settings import BACKEND_DIR  # noqa: F401  (importing settings loads backend/.env)


@dataclass(frozen=True)
class AppConfig:
    frontend_url: str = field(default_factory=lambda: os.getenv(Env.FRONTEND_URL, DEFAULT_FRONTEND_URL))
    cors_origins: tuple[str, ...] = field(default_factory=lambda: tuple(
        o.strip() for o in os.getenv(Env.CORS_ORIGINS, DEFAULT_CORS_ORIGINS).split(",") if o.strip()))
    log_level: str = field(default_factory=lambda: os.getenv(Env.LOG_LEVEL, DEFAULT_LOG_LEVEL))
    vapid_public_key: str = field(default_factory=lambda: os.getenv(Env.VAPID_PUBLIC_KEY, "").strip())
    vapid_private_key: str = field(default_factory=lambda: os.getenv(Env.VAPID_PRIVATE_KEY, "").strip(), repr=False)
    vapid_subject: str = field(default_factory=lambda: os.getenv(Env.VAPID_SUBJECT, "").strip())
    push_reminders: bool = field(default_factory=lambda: os.getenv(Env.PUSH_REMINDERS, "").strip().lower()
                                 in ("1", "on", "true", "yes"))
    push_reminder_times: tuple[str, ...] = field(default_factory=lambda: tuple(
        t.strip() for t in os.getenv(Env.PUSH_REMINDER_TIMES, DEFAULT_PUSH_REMINDER_TIMES).split(",") if t.strip()))

    @property
    def push_configured(self) -> bool:
        return bool(self.vapid_public_key and self.vapid_private_key)

    @property
    def push_subject(self) -> str:
        """Contact for push services: VAPID_SUBJECT, else the app's https address."""
        if self.vapid_subject:
            return self.vapid_subject
        return self.frontend_url if self.frontend_url.startswith("https://") else "https://localhost"
