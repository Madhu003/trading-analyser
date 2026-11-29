"""Upstox login (daily token) and live quotes."""
from __future__ import annotations

from screener.repositories import Repositories
from screener.settings import Settings
from screener.universe import Universe
from screener.upstox import UpstoxClient

from ..errors import BadRequest, Unauthorized


class UpstoxService:
    def __init__(self, settings: Settings, repos: Repositories):
        self.s, self.repos = settings, repos
        self.client = UpstoxClient(settings)

    def status(self) -> dict:
        status = {"configured": bool(self.s.upstox_api_key and self.s.upstox_api_secret), "connected": False}
        if self.s.has_upstox_token:
            try:
                status.update(connected=True, **self.client.profile())
            except Exception as exc:
                status["error"] = f"Token rejected ({exc.__class__.__name__}) — log in again"
        return status

    def login_url(self) -> str:
        try:
            return self.client.login_url()
        except RuntimeError as exc:
            raise BadRequest(str(exc))

    def complete_login(self, code: str) -> None:
        try:
            self.client.exchange_code(code)
        except Exception as exc:
            raise BadRequest(f"Upstox token exchange failed: {exc}")

    def quotes(self, symbols: list[str]) -> dict[str, float | None]:
        s = Settings.load({"symbols": symbols})
        stocks = Universe(s, self.repos).stocks()
        try:
            prices = UpstoxClient(s).ltp([x.upstox_key for x in stocks])
        except RuntimeError as exc:
            raise Unauthorized(str(exc))
        return {x.symbol: prices.get(x.upstox_key) for x in stocks}
