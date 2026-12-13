"""9/21 EMA crossover strategy: options, live signal, backtest."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends

from ..dependencies import get_ema_service
from ..services import EmaService

router = APIRouter(prefix="/api/ema", tags=["ema"])


@router.get("/options", summary="Instruments, timeframes and default settings")
def options(svc: EmaService = Depends(get_ema_service)) -> dict[str, Any]:
    return svc.options()


@router.post("/signal", summary="Where the strategy stands now (body = settings)")
def signal(settings: dict[str, Any] = Body(default_factory=dict), svc: EmaService = Depends(get_ema_service)) -> dict[str, Any]:
    return svc.signal(settings)


@router.post("/backtest", summary="Backtest the crossover (body = settings); saved as the latest")
def backtest(settings: dict[str, Any] = Body(default_factory=dict), svc: EmaService = Depends(get_ema_service)) -> dict[str, Any]:
    return svc.backtest(settings)


@router.post("/scan", summary="Signal or backtest of every stock in a list (body: {kind, settings, stocks}); nothing is ordered")
def scan(body: dict[str, Any] = Body(...), svc: EmaService = Depends(get_ema_service)) -> dict[str, Any]:
    return svc.scan(body)


@router.post("/backtest/cancel", summary="Cancel the EMA backtest that is running")
def cancel(svc: EmaService = Depends(get_ema_service)) -> dict[str, Any]:
    return svc.cancel_backtest()


@router.get("/configs", summary="Configurations saved from backtests")
def configs(svc: EmaService = Depends(get_ema_service)) -> list[dict[str, Any]]:
    return svc.configs()


@router.post("/configs", summary="Save a backtest's settings + stocks + results under a name (body: {name, settings, stocks, results})")
def save_config(body: dict[str, Any] = Body(...), svc: EmaService = Depends(get_ema_service)) -> list[dict[str, Any]]:
    return svc.save_config(body)


@router.delete("/configs/{config_id}", summary="Delete a saved configuration")
def delete_config(config_id: str, svc: EmaService = Depends(get_ema_service)) -> list[dict[str, Any]]:
    return svc.delete_config(config_id)


@router.get("/backtest/latest", summary="The latest saved EMA backtest")
def latest(svc: EmaService = Depends(get_ema_service)) -> dict[str, Any]:
    return svc.last_backtest()


@router.get("/options/positions", summary="Options bought from the EMA signal (synced with Upstox), with live P&L")
def option_positions(svc: EmaService = Depends(get_ema_service)) -> dict[str, Any]:
    return svc.option_positions()


@router.post("/options/preview", summary="Plan an option buy for the current signal + checks + confirm token (nothing placed)")
def option_preview(body: dict[str, Any] = Body(default_factory=dict), svc: EmaService = Depends(get_ema_service)) -> dict[str, Any]:
    return svc.option_preview(body)


@router.post("/equity/preview", summary="Plan an intraday share buy of a stock from its signal + confirm token (nothing placed)")
def equity_preview(body: dict[str, Any] = Body(default_factory=dict), svc: EmaService = Depends(get_ema_service)) -> dict[str, Any]:
    return svc.equity_preview(body)


@router.post("/options/{position_id}/exit/preview", summary="Plan selling an EMA option position + confirm token")
def option_exit_preview(position_id: int, svc: EmaService = Depends(get_ema_service)) -> dict[str, Any]:
    return svc.option_exit_preview(position_id)


@router.post("/options/place", summary="Place exactly the previewed option order (needs the confirm token) — REAL order")
def option_place(body: dict[str, Any] = Body(...), svc: EmaService = Depends(get_ema_service)) -> dict[str, Any]:
    return svc.option_place(str(body.get("confirm_token") or ""))
