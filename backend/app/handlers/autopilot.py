"""Intraday autopilot (day plans) and index stock lists."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends

from ..dependencies import get_autopilot_service, get_index_service
from ..services.autopilot import AutoPilotService, IndexService

router = APIRouter(prefix="/api/autopilot", tags=["autopilot"])
market_router = APIRouter(prefix="/api/market", tags=["market"])


@router.get("", summary="Today's day plan, its positions, activity log and P&L (+ past plans)")
def status(svc: AutoPilotService = Depends(get_autopilot_service)) -> dict[str, Any]:
    return svc.status()


@router.post("/preview", summary="Check a day plan and get a one-time confirm token (nothing starts yet)")
def preview(plan: dict[str, Any] = Body(default_factory=dict), svc: AutoPilotService = Depends(get_autopilot_service)) -> dict[str, Any]:
    return svc.preview(plan)


@router.post("/arm", summary="Start the previewed plan (needs the confirm token) — it then trades by itself")
def arm(body: dict[str, Any] = Body(...), svc: AutoPilotService = Depends(get_autopilot_service)) -> dict[str, Any]:
    return svc.arm(str(body.get("confirm_token") or ""))


@router.post("/{plan_id}/pause", summary="Pause (no new trades) or resume (body {paused: false})")
def pause(plan_id: int, body: dict[str, Any] = Body(default_factory=dict),
          svc: AutoPilotService = Depends(get_autopilot_service)) -> dict[str, Any]:
    return svc.pause(plan_id, bool(body.get("paused", True)))


@router.post("/{plan_id}/stop", summary="Stop the plan now: sell everything it holds")
def stop(plan_id: int, svc: AutoPilotService = Depends(get_autopilot_service)) -> dict[str, Any]:
    return svc.stop(plan_id)


@router.get("/{plan_id}", summary="One plan's activity log and positions")
def events(plan_id: int, svc: AutoPilotService = Depends(get_autopilot_service)) -> dict[str, Any]:
    return svc.events(plan_id)


@market_router.get("/indices", summary="Index stock lists you can pick from (+ indices traded with options)")
def indices(svc: IndexService = Depends(get_index_service)) -> dict[str, Any]:
    return svc.catalogue()


@market_router.get("/indices/{index_id}", summary="The stocks of one index (from NSE Indices, refreshed weekly)")
def members(index_id: str, svc: IndexService = Depends(get_index_service)) -> dict[str, Any]:
    return svc.members(index_id)
