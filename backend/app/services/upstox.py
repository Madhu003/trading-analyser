"""Upstox login (the only source of the access token), logout and live quotes."""
from __future__ import annotations

import secrets
import time
from threading import Lock

from screener.constants import Limits
from screener.repositories import Repositories
from screener.settings import Settings, TokenStore
from screener.universe import Universe
from screener.upstox import UpstoxClient

from ..errors import BadRequest, Unauthorized


class LoginStates:
    """One-time `state` values sent to Upstox, so a callback is accepted only for a login started here."""

    _states: dict[str, float] = {}
    _lock = Lock()

    @classmethod
    def new(cls) -> str:
        state = secrets.token_urlsafe(24)
        with cls._lock:
            now = time.monotonic()
            for k in [k for k, t in cls._states.items() if now - t > Limits.LOGIN_STATE_TTL_SECONDS]:
                del cls._states[k]
            cls._states[state] = now
        return state

    @classmethod
    def consume(cls, state: str | None) -> bool:
        with cls._lock:
            started = cls._states.pop(state or "", None)
        return started is not None and time.monotonic() - started <= Limits.LOGIN_STATE_TTL_SECONDS


class UpstoxService:
    def __init__(self, settings: Settings, repos: Repositories):
        self.s, self.repos = settings, repos
        self.client = UpstoxClient(settings)

    def status(self) -> dict:
        token = TokenStore(self.s.db_schema).info()
        status = {"configured": bool(self.s.upstox_api_key and self.s.upstox_api_secret), "connected": False,
                  "token_issued_at": token["issued_at"] if token["token"] else None,
                  "token_expires_at": token["expires_at"] if token["token"] else None}
        status["token_source"] = self.s.upstox_token_source or None
        if token["expired"] and self.s.upstox_token_source != "env":
            status["error"] = "Today's Upstox login has expired (tokens end at 3:30 AM IST) — connect again"
        if self.s.has_upstox_token:
            try:
                status.update(connected=True, **self.client.profile())
            except Exception as exc:
                status["error"] = f"Token rejected ({exc.__class__.__name__}) — connect again"
        return status

    def login_url(self) -> str:
        try:
            return self.client.login_url(state=LoginStates.new())
        except RuntimeError as exc:
            raise BadRequest(str(exc))

    def complete_login(self, code: str | None, state: str | None, error: str | None = None) -> None:
        """Called by the Upstox redirect. Saves the new token; raises BadRequest with a readable reason."""
        started_here = LoginStates.consume(state)   # always used up, whatever the outcome
        if error:
            raise BadRequest(f"Upstox login was not completed ({error})")
        if not started_here:
            raise BadRequest("Login link expired or not started from this app — click Connect Upstox again")
        if not code:
            raise BadRequest("Upstox did not return a login code")
        try:
            self.client.exchange_code(code)
        except Exception as exc:
            raise BadRequest(f"Upstox token exchange failed: {exc}")

    def logout(self) -> dict:
        self.client.logout()
        return {"configured": bool(self.s.upstox_api_key and self.s.upstox_api_secret), "connected": False}

    def quotes(self, symbols: list[str]) -> dict[str, float | None]:
        s = Settings.load({"symbols": symbols})
        stocks = Universe(s, self.repos).stocks()
        try:
            prices = UpstoxClient(s).ltp([x.upstox_key for x in stocks])
        except RuntimeError as exc:
            raise Unauthorized(str(exc))
        return {x.symbol: prices.get(x.upstox_key) for x in stocks}
