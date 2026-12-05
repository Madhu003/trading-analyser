"""Trading mode (live / paper) and the paper account."""
from __future__ import annotations

from screener.constants import ORDER_MODE_LIVE, ORDER_MODE_PAPER
from screener.paper import PaperAccount, TradingMode
from screener.repositories import Repositories

from ..errors import Unprocessable


class TradingService:
    def __init__(self, repos: Repositories):
        self.repos = repos

    def state(self) -> dict:
        return {"mode": TradingMode.get(self.repos), "modes": [ORDER_MODE_LIVE, ORDER_MODE_PAPER],
                "paper": PaperAccount(self.repos).summary()}

    def set_mode(self, mode: str) -> dict:
        try:
            TradingMode.set(self.repos, mode)
        except ValueError as exc:
            raise Unprocessable(str(exc))
        return self.state()

    def reset_paper(self, starting_cash: float | None) -> dict:
        try:
            PaperAccount(self.repos).reset(starting_cash)
        except (TypeError, ValueError) as exc:
            raise Unprocessable(str(exc))
        return self.state()
