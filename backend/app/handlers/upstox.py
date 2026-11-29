"""Upstox login flow and live quotes."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from fastapi.responses import RedirectResponse

from ..config import AppConfig
from ..dependencies import get_config, get_upstox_service
from ..models import UpstoxStatus
from ..services import UpstoxService

router = APIRouter(prefix="/api", tags=["upstox"])


@router.get("/upstox/status", response_model=UpstoxStatus, response_model_exclude_unset=True)
def status(svc: UpstoxService = Depends(get_upstox_service)):
    return svc.status()


@router.get("/upstox/login", summary="Redirect to the Upstox login page")
def login(svc: UpstoxService = Depends(get_upstox_service)):
    return RedirectResponse(svc.login_url())


@router.get("/upstox/callback", summary="Upstox redirects here with ?code= ; saves today's token")
def callback(code: str = Query(...), svc: UpstoxService = Depends(get_upstox_service),
             config: AppConfig = Depends(get_config)):
    svc.complete_login(code)
    return RedirectResponse(f"{config.frontend_url}/?upstox=connected")


@router.get("/quotes", response_model=dict[str, float | None], summary="Live LTP, e.g. ?symbols=TCS,INFY")
def quotes(symbols: str, svc: UpstoxService = Depends(get_upstox_service)):
    return svc.quotes(symbols.split(","))
