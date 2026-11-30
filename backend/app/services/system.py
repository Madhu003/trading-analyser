"""App settings and database status."""
from __future__ import annotations

from screener.repositories import Repositories
from screener.settings import Settings


class SystemService:
    def __init__(self, settings: Settings, repos: Repositories):
        self.s, self.repos = settings, repos

    def settings(self) -> dict:
        return self.s.public_dict()

    def storage(self) -> dict:
        return {"type": "supabase", "connected": True, "keep_runs": self.s.keep_runs, **self.repos.stats.stats()}
