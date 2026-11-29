"""Shared base for repositories: each one owns the SQL for one group of tables."""
from __future__ import annotations

from ..db import Database


class Repository:
    def __init__(self, db: Database):
        self.db = db
