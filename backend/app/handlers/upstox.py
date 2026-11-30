"""Upstox login flow and live quotes."""
from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Depends, Query
from fastapi.responses import RedirectResponse

from ..config import AppConfig
from ..errors import BadRequest
from ..dependencies import get_config, get_upstox_service
from ..models import LoginUrl, UpstoxStatus
from ..services import UpstoxService

router = APIRouter(prefix="/api", tags=["upstox"])
public_router = APIRouter(prefix="/api", tags=["upstox"])  # Upstox's redirect can't carry our sign-in


@router.get("/upstox/status", response_model=UpstoxStatus, response_model_exclude_unset=True)
def status(svc: UpstoxService = Depends(get_upstox_service)):
    return svc.status()


@router.get("/upstox/login-url", response_model=LoginUrl, summary="Upstox login page URL (with a one-time state)")
def login_url(svc: UpstoxService = Depends(get_upstox_service)):
    return {"url": svc.login_url()}


@public_router.get("/upstox/callback", summary="Upstox redirects here with ?code=&state= ; saves today's token")
def callback(code: str | None = Query(None), state: str | None = Query(None), error: str | None = Query(None),
             svc: UpstoxService = Depends(get_upstox_service), config: AppConfig = Depends(get_config)):
    try:
        svc.complete_login(code, state, error)
    except BadRequest as exc:  # back to the app with the reason, instead of a bare JSON error page
        return RedirectResponse(f"{config.frontend_url}/?upstox=error&reason={quote(exc.detail)}")
    return RedirectResponse(f"{config.frontend_url}/?upstox=connected")


@router.post("/upstox/logout", response_model=UpstoxStatus, response_model_exclude_unset=True,
             summary="Revoke today's Upstox token and forget it")
def logout(svc: UpstoxService = Depends(get_upstox_service)):
    return svc.logout()


@router.get("/quotes", response_model=dict[str, float | None], summary="Live LTP, e.g. ?symbols=TCS,INFY")
def quotes(symbols: str, svc: UpstoxService = Depends(get_upstox_service)):
    return svc.quotes(symbols.split(","))
