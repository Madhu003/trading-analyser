"""Trading mode: live (real Upstox orders, the default) or paper (virtual money, nothing sent to Upstox)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends

from ..dependencies import get_trading_service
from ..services import TradingService

router = APIRouter(prefix="/api/trading", tags=["trading"])


@router.get("", summary="Current mode and the paper account")
def state(svc: TradingService = Depends(get_trading_service)) -> dict[str, Any]:
    return svc.state()


@router.post("/mode", summary="Switch the whole app between live and paper trading (body: {mode})")
def set_mode(body: dict[str, Any] = Body(...), svc: TradingService = Depends(get_trading_service)) -> dict[str, Any]:
    return svc.set_mode(str(body.get("mode") or ""))


@router.post("/paper/reset", summary="Delete every paper order / position and start again (body: {starting_cash})")
def reset(body: dict[str, Any] = Body(default_factory=dict), svc: TradingService = Depends(get_trading_service)) -> dict[str, Any]:
    return svc.reset_paper(body.get("starting_cash"))
