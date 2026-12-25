"""Real Upstox orders — preview, then place with the one-time confirm token. Never automatic."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from ..dependencies import get_orders_service
from ..models import OrderLog, OrderPreview, PlacedOrder, PlaceRequest, PreviewRequest
from ..services import OrdersAppService

router = APIRouter(prefix="/api/orders", tags=["orders"])
EXCLUDE_UNSET = {"response_model_exclude_unset": True}


@router.get("", response_model=OrderLog, summary="This tool's order log + limits", **EXCLUDE_UNSET)
def order_log(svc: OrdersAppService = Depends(get_orders_service)):
    return svc.log()


@router.post("/preview", response_model=OrderPreview, summary="Plan + guardrail checks + confirm token (nothing placed)",
             **EXCLUDE_UNSET)
def preview(req: PreviewRequest, svc: OrdersAppService = Depends(get_orders_service)):
    return svc.preview(req.action, req.symbol, req.qty, req.price, req.stop_loss, req.target, req.trail_pct)


@router.post("/place", response_model=PlacedOrder, summary="Place exactly the previewed order (needs the confirm token)",
             **EXCLUDE_UNSET)
def place(req: PlaceRequest, svc: OrdersAppService = Depends(get_orders_service)):
    return svc.place(req.confirm_token)
