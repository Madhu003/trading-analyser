"""
Upstox login tests — no network, temporary database (your real token is untouched).
Run:  .venv/bin/python -m tests.test_upstox_login
"""
from __future__ import annotations

import os
import tempfile
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from screener.constants import IST, TOKEN_KV_KEY, Env
from screener.repositories import Repositories
from screener.settings import Settings, TokenStore


def check_expiry():
    e = TokenStore.expiry
    assert e("2026-11-30T09:00:00+05:30") == datetime(2026, 12, 1, 3, 30, tzinfo=IST)   # morning login -> next day
    assert e("2026-11-30T23:59:00+05:30") == datetime(2026, 12, 1, 3, 30, tzinfo=IST)
    assert e("2026-12-01T02:00:00+05:30") == datetime(2026, 12, 1, 3, 30, tzinfo=IST)   # before 3:30 -> same day
    assert e("2026-11-30T03:30:00+05:30") == datetime(2026, 12, 1, 3, 30, tzinfo=IST)
    assert e(None) is None


def check_store(db_file: Path):
    store, kv = TokenStore(db_file), Repositories.for_db_file(db_file).kv
    assert store.read() == ""
    store.save("fresh-token")
    info = store.info()
    assert info["token"] == "fresh-token" and not info["expired"] and info["expires_at"]
    # an old login (yesterday morning) has expired
    with kv.db.conn() as c:
        c.execute("UPDATE kv SET updated_at = ? WHERE key = ?", ("2020-01-01T09:00:00+05:30", TOKEN_KV_KEY))
    info = store.info()
    assert info["token"] == "" and info["expired"]
    store.clear()
    assert kv.get(TOKEN_KV_KEY) == (None, None)


def check_env_token_ignored(db_file: Path, cfg: Path):
    os.environ[Env.UPSTOX_ACCESS_TOKEN] = "pasted-in-env"
    try:
        s = Settings.load(config_file=cfg)
        assert s.upstox_access_token == "", "token must come only from the login"
        TokenStore(db_file).save("from-login")
        assert Settings.load(config_file=cfg).upstox_access_token == "from-login"
    finally:
        del os.environ[Env.UPSTOX_ACCESS_TOKEN]
        TokenStore(db_file).clear()


def check_login_flow(db_file: Path, cfg: Path):
    from app.config import AppConfig
    from app.handlers.upstox import callback
    from app.services.upstox import LoginStates, UpstoxService

    s = replace(Settings.load(config_file=cfg), upstox_api_key="key", upstox_api_secret="secret")
    svc = UpstoxService(s, Repositories.for_db_file(db_file))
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
    assert TokenStore(db_file).read() == ""

    # a real login: the code is exchanged (stubbed here) and the token saved
    state = parse_qs(urlparse(svc.login_url()).query)["state"][0]
    svc.client.exchange_code = lambda code: TokenStore(db_file).save(f"token-for-{code}")
    assert location(code="good", state=state).endswith("?upstox=connected")
    assert TokenStore(db_file).read() == "token-for-good"
    assert "upstox=error" in location(code="good", state=state), "state is single use"


def main():
    tmp = Path(tempfile.mkdtemp())
    db_file = tmp / "test.sqlite3"
    cfg = tmp / "config.yaml"
    cfg.write_text(f"db_path: {db_file}\n")
    check_expiry()
    check_store(db_file)
    check_env_token_ignored(db_file, cfg)
    check_login_flow(db_file, cfg)
    print("upstox login tests passed")


if __name__ == "__main__":
    main()
