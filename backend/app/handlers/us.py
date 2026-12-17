"""US stocks (Upstox US orders, Yahoo prices): four systems, paper by default. Start needs a previewed confirm token."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends

from ..dependencies import get_us_service
from ..services.us import UsService

router = APIRouter(prefix="/api/us", tags=["us"])


@router.get("", summary="Connection, market, the four systems, the paper account and (when connected) live funds / holdings")
def status(svc: UsService = Depends(get_us_service)) -> dict[str, Any]:
    return svc.status()


@router.post("/backtest", summary="Backtest a system {system, config, symbols, years, start_cash} on Yahoo history")
def backtest(body: dict[str, Any] = Body(default_factory=dict), svc: UsService = Depends(get_us_service)) -> dict[str, Any]:
    return svc.backtest(body)


@router.get("/{system_id}", summary="One system: state, events, positions, orders, watch list, last decision")
def detail(system_id: str, svc: UsService = Depends(get_us_service)) -> dict[str, Any]:
    return svc.detail(system_id)


@router.post("/{system_id}/scan", summary="What the system would do now (read-only: no orders)")
def scan(system_id: str, svc: UsService = Depends(get_us_service)) -> dict[str, Any]:
    return svc.scan(system_id)


@router.post("/{system_id}/preview", summary="Check a setup {config, live, capital_usd, limits}; returns a one-time confirm token")
def preview(system_id: str, body: dict[str, Any] = Body(default_factory=dict), svc: UsService = Depends(get_us_service)) -> dict[str, Any]:
    return svc.preview(system_id, body)


@router.post("/{system_id}/start", summary="Start the previewed system (needs the confirm token)")
def start(system_id: str, body: dict[str, Any] = Body(default_factory=dict), svc: UsService = Depends(get_us_service)) -> dict[str, Any]:
    return svc.start(str(body.get("confirm_token") or ""), system_id)


@router.post("/{system_id}/stop", summary="Stop the system; {close_all: true} also sells what it holds. Open orders are cancelled")
def stop(system_id: str, body: dict[str, Any] = Body(default_factory=dict), svc: UsService = Depends(get_us_service)) -> dict[str, Any]:
    return svc.stop(system_id, bool(body.get("close_all")))
