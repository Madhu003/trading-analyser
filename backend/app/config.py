"""Environment-specific settings for the web app (values come from backend/.env)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field

from screener.constants import DEFAULT_CORS_ORIGINS, DEFAULT_FRONTEND_URL, DEFAULT_LOG_LEVEL, Env
from screener.settings import BACKEND_DIR  # noqa: F401  (importing settings loads backend/.env)


@dataclass(frozen=True)
class AppConfig:
    frontend_url: str = field(default_factory=lambda: os.getenv(Env.FRONTEND_URL, DEFAULT_FRONTEND_URL))
    cors_origins: tuple[str, ...] = field(default_factory=lambda: tuple(
        o.strip() for o in os.getenv(Env.CORS_ORIGINS, DEFAULT_CORS_ORIGINS).split(",") if o.strip()))
    log_level: str = field(default_factory=lambda: os.getenv(Env.LOG_LEVEL, DEFAULT_LOG_LEVEL))
