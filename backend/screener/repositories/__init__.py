"""
Repositories — the only place SQL is written. Everything else asks a repository.

    repos = Repositories.for_db_file(settings.db_file)
    repos.runs.latest()            repos.orders.add(row)        repos.prices.load("upstox", ["TCS"])
"""
from __future__ import annotations

from pathlib import Path

from ..db import Database
from .market import PriceRepository, UniverseRepository
from .runs import RunRepository
from .system import KeyValueRepository, StatsRepository
from .trading import OrderRepository, ToolPositionRepository


class Repositories:
    """All repositories over one database."""

    def __init__(self, db: Database):
        self.db = db
        self.runs = RunRepository(db)
        self.universe = UniverseRepository(db)
        self.prices = PriceRepository(db)
        self.orders = OrderRepository(db)
        self.tool_positions = ToolPositionRepository(db)
        self.kv = KeyValueRepository(db)
        self.stats = StatsRepository(db)

    @classmethod
    def for_db_file(cls, path: Path | str | None = None) -> "Repositories":
        return cls(Database.open(path))


__all__ = ["Repositories", "RunRepository", "UniverseRepository", "PriceRepository", "OrderRepository",
           "ToolPositionRepository", "KeyValueRepository", "StatsRepository"]
