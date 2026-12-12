"""52-week breakout weekly automated plan (paper or real money, fixed when confirmed)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends

from ..dependencies import get_weekly_plan_service

router = APIRouter(prefix="/api/weekly-plan", tags=["autopilot"])


@router.get("", summary="The 52-week weekly plan, its activity log, money and positions")
def status(svc=Depends(get_weekly_plan_service)) -> dict[str, Any]:
    return svc.status()


@router.post("/preview", summary="Check a weekly plan and get a one-time confirm token (nothing starts yet)")
def preview(body: dict[str, Any] = Body(default_factory=dict), svc=Depends(get_weekly_plan_service)) -> dict[str, Any]:
    return svc.preview(body)


@router.post("/arm", summary="Start the previewed plan (needs the confirm token) — it then buys each week by itself")
def arm(body: dict[str, Any] = Body(...), svc=Depends(get_weekly_plan_service)) -> dict[str, Any]:
    return svc.arm(str(body.get("confirm_token") or ""))


@router.post("/pause", summary="Pause (no new buys) or resume (body {paused: false})")
def pause(body: dict[str, Any] = Body(default_factory=dict), svc=Depends(get_weekly_plan_service)) -> dict[str, Any]:
    return svc.pause(bool(body.get("paused", True)))


@router.post("/stop", summary="Stop the plan; sells what it bought unless body {sell_all: false}")
def stop(body: dict[str, Any] = Body(default_factory=dict), svc=Depends(get_weekly_plan_service)) -> dict[str, Any]:
    return svc.stop(bool(body.get("sell_all", True)))
