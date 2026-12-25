"""
Shared pytest fixtures. Every test gets a throwaway SQLite database (never the real one), no network:
  repos       repositories over a fresh temporary database
  universe    a small NIFTY list in memory (no NSE download)
  client      the FastAPI app with a signed-in test user (Firebase is skipped), on that database
  anon        the same app without the test user (to check sign-in is enforced)
"""
from __future__ import annotations

import time

import pytest
from fastapi import Request

from tests.temp_schema import temp_schema

STOCKS = [
    {"symbol": "TCS", "name": "Tata Consultancy Services", "industry": "IT", "isin": "INE467B01029"},
    {"symbol": "INFY", "name": "Infosys", "industry": "IT", "isin": "INE009A01021"},
    {"symbol": "RELIANCE", "name": "Reliance Industries", "industry": "Oil", "isin": "INE002A01018"},
]
TEST_EMAIL = "tester@example.com"


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Tests never call Upstox or NSE: market status and the holiday list fail fast (code falls back to the clock)."""
    from app.services import push
    from screener import upstox

    def offline(*_a, **_k):
        raise ConnectionError("no network in tests")

    monkeypatch.setattr(upstox.UpstoxClient, "market_status", offline)
    monkeypatch.setattr(push.MarketCalendar, "holidays", classmethod(lambda cls, year: set()))


@pytest.fixture(autouse=True)
def never_the_real_database(monkeypatch):
    """Every test points the default database at a throwaway schema, so code that opens "the" database without the
    `repos` fixture (Repositories.for_schema(None), Settings.load()) can never touch the developer's real one."""
    import secrets

    from screener.constants import Env
    from screener.db import Database

    name = f"test_{secrets.token_hex(4)}"
    monkeypatch.setenv(Env.DB_SCHEMA, name)
    yield
    db = Database._instances.pop(name, None)
    if db is not None:
        db.drop_schema()


@pytest.fixture
def repos(monkeypatch):
    monkeypatch.delenv("UPSTOX_ACCESS_TOKEN", raising=False)    # tests never use a real Upstox token
    monkeypatch.delenv("PUSH_REMINDERS", raising=False)
    monkeypatch.setenv("AUTOPILOT", "off")                     # no background day-plan thread in tests
    monkeypatch.setenv("CRYPTO_BOT", "off")                    # no background crypto bot thread in tests
    monkeypatch.setenv("US_BOT", "off")                        # no background US systems thread in tests
    monkeypatch.delenv("MUDREX_API_SECRET", raising=False)
    with temp_schema() as r:
        yield r


@pytest.fixture
def universe(repos):
    from screener.universe import Universe

    repos.universe.replace(STOCKS)
    old = Universe._memory
    Universe._memory = (time.time(), STOCKS)
    yield STOCKS
    Universe._memory = old


def _app(signed_in: bool):
    from app.auth import User, require_user
    from app.main import create_app

    app = create_app()
    if signed_in:
        def fake_user(request: Request):
            u = User(uid="test", email=TEST_EMAIL, name="Tester", provider="google.com")
            request.state.user = u
            return u
        app.dependency_overrides[require_user] = fake_user
    return app


@pytest.fixture
def client(repos, universe):
    from fastapi.testclient import TestClient

    with TestClient(_app(True)) as c:
        yield c


@pytest.fixture
def anon(repos):
    from fastapi.testclient import TestClient

    with TestClient(_app(False)) as c:
        yield c
