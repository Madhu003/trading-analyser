"""
Upstox login tests — no Upstox calls; a throwaway SQLite database (your real token is untouched).
Run:  .venv/bin/python -m tests.test_upstox_login
"""
from __future__ import annotations

import os
from dataclasses import replace
from datetime import datetime
from urllib.parse import parse_qs, urlparse

from screener.constants import IST, TOKEN_KV_KEY, Env
from screener.repositories import Repositories
from screener.settings import Settings, TokenStore
from tests.temp_schema import temp_schema


def check_expiry():
    e = TokenStore.expiry
    assert e("2026-11-30T09:00:00+05:30") == datetime(2026, 12, 1, 3, 30, tzinfo=IST)   # morning login -> next day
    assert e("2026-11-30T23:59:00+05:30") == datetime(2026, 12, 1, 3, 30, tzinfo=IST)
    assert e("2026-12-01T02:00:00+05:30") == datetime(2026, 12, 1, 3, 30, tzinfo=IST)   # before 3:30 -> same day
    assert e("2026-11-30T03:30:00+05:30") == datetime(2026, 12, 1, 3, 30, tzinfo=IST)
    assert e(None) is None


def check_store(schema: str):
    store, kv = TokenStore(schema), Repositories.for_schema(schema).kv
    assert store.read() == ""
    store.save("fresh-token")
    info = store.info()
    assert info["token"] == "fresh-token" and not info["expired"] and info["expires_at"]
    # an old login (yesterday morning) has expired
    from sqlalchemy import update

    from screener.db import KeyValue

    with kv.db.conn() as c:
        c.execute(update(KeyValue).where(KeyValue.key == TOKEN_KV_KEY).values(updated_at="2020-01-01T09:00:00+05:30"))
    info = store.info()
    assert info["token"] == "" and info["expired"]
    store.clear()
    assert kv.get(TOKEN_KV_KEY) == (None, None)


def check_env_token_fallback(schema: str):
    os.environ[Env.UPSTOX_ACCESS_TOKEN] = "pasted-in-env"
    try:
        s = Settings.load()
        assert (s.upstox_access_token, s.upstox_token_source) == ("pasted-in-env", "env"), "env token is the fallback"
        TokenStore(schema).save("from-login")
        s = Settings.load()
        assert (s.upstox_access_token, s.upstox_token_source) == ("from-login", "login"), "the login wins"
    finally:
        del os.environ[Env.UPSTOX_ACCESS_TOKEN]
        TokenStore(schema).clear()


def check_login_flow(schema: str):
    from app.config import AppConfig
    from app.handlers.upstox import callback
    from app.services.upstox import LoginStates, UpstoxService

    s = replace(Settings.load(), upstox_api_key="key", upstox_api_secret="secret")
    svc = UpstoxService(s, Repositories.for_schema(schema))
    config = AppConfig(frontend_url="http://app", cors_origins=(), log_level="INFO")

    url = svc.login_url()
    q = parse_qs(urlparse(url).query)
    assert q["client_id"] == ["key"] and q["state"][0]
    state = q["state"][0]

    def location(**kw):
        return callback(svc=svc, config=config, **{"code": None, "state": None, "error": None, **kw}).headers["location"]

    # a callback that wasn't started by this app is refused, nothing is saved
    assert "upstox=error" in location(code="abc", state="forged")
    assert "upstox=error" in location(code="abc")
    # user cancelled on the Upstox page
    assert "upstox=error" in location(error="access_denied", state=state)
    # the state was used up by the cancelled attempt -> a replay is refused too
    assert not LoginStates.consume(state)
    assert TokenStore(schema).read() == ""

    # a real login: the code is exchanged (stubbed here) and the token saved
    state = parse_qs(urlparse(svc.login_url()).query)["state"][0]
    svc.client.exchange_code = lambda code: TokenStore(schema).save(f"token-for-{code}")
    assert location(code="good", state=state).endswith("?upstox=connected")
    assert TokenStore(schema).read() == "token-for-good"
    assert "upstox=error" in location(code="good", state=state), "state is single use"


def main():
    with temp_schema() as repos:
        schema = repos.db.schema
        check_expiry()
        check_store(schema)
        check_env_token_fallback(schema)
        check_login_flow(schema)
    print("upstox login tests passed")


if __name__ == "__main__":
    main()


def test_upstox_login_suite():
    """The original end-to-end checks of this file, run by pytest."""
    main()
