"""
Repositories — the only place SQL is written. Everything else asks a repository.

    repos = Repositories.for_schema(settings.db_schema)
    repos.runs.latest()            repos.orders.add(row)        repos.prices.load("upstox", ["TCS"])
"""
from __future__ import annotations

from ..db import Database
from .books import JournalRepository, StorageRepository, WealthRepository
from .market import PriceRepository, UniverseRepository
from .runs import RunRepository
from .system import KeyValueRepository, PushSubscriptionRepository, StatsRepository
from .trading import DayPlanRepository, OptionPositionRepository, OrderRepository, ToolPositionRepository


class Repositories:
    """All repositories over one database (a SQLite file, see screener/db.py)."""

    def __init__(self, db: Database):
        self.db = db
        self.runs = RunRepository(db)
        self.universe = UniverseRepository(db)
        self.prices = PriceRepository(db)
        self.orders = OrderRepository(db)
        self.tool_positions = ToolPositionRepository(db)
        self.kv = KeyValueRepository(db)
        self.stats = StatsRepository(db)
        self.push = PushSubscriptionRepository(db)
        self.journal = JournalRepository(db)
        self.options = OptionPositionRepository(db)
        self.storage = StorageRepository(db)
        self.plans = DayPlanRepository(db)
        self.wealth = WealthRepository(db)

    @classmethod
    def for_schema(cls, schema: str | None = None) -> "Repositories":
        return cls(Database.open(schema))


__all__ = ["Repositories", "RunRepository", "UniverseRepository", "PriceRepository", "OrderRepository",
           "ToolPositionRepository", "KeyValueRepository", "StatsRepository", "PushSubscriptionRepository",
           "JournalRepository", "StorageRepository", "OptionPositionRepository", "DayPlanRepository"]
