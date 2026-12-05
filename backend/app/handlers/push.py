"""Push notifications: subscribe this device, unsubscribe, send a test."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, Request

from ..dependencies import get_push_service
from ..services import PushService

router = APIRouter(prefix="/api/push", tags=["push"])


@router.get("", summary="Server push config and this user's devices")
def info(request: Request, svc: PushService = Depends(get_push_service)) -> dict[str, Any]:
    return svc.info(request.state.user.email)


@router.post("/subscribe", summary="Save this browser's PushSubscription (body = subscription JSON)")
def subscribe(request: Request, subscription: dict[str, Any] = Body(...),
              svc: PushService = Depends(get_push_service)) -> dict[str, Any]:
    return svc.subscribe(subscription, request.state.user.email, request.headers.get("user-agent", ""))


@router.post("/unsubscribe", summary="Forget one device (body = {endpoint})")
def unsubscribe(request: Request, body: dict[str, Any] = Body(...),
                svc: PushService = Depends(get_push_service)) -> dict[str, Any]:
    return svc.unsubscribe(str(body.get("endpoint") or ""), request.state.user.email)


@router.post("/test", summary="Send a test notification to this user's devices")
def test(request: Request, svc: PushService = Depends(get_push_service)) -> dict[str, int]:
    return svc.test(request.state.user.email)


@router.post("/remind-now", summary="Send the 'connect Upstox' reminder to this user's devices now")
def remind_now(request: Request, svc: PushService = Depends(get_push_service)) -> dict[str, int]:
    return svc.send(svc.login_reminder_payload(), request.state.user.email)
