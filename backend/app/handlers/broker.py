"""Read-only Upstox account views, the tool portfolio, sync and the Upstox check."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from ..dependencies import get_broker_service
from ..models import BrokerOrder, BrokerOverview, GttOrder, Holding, Position, SyncResult, Tally, ToolPositions, Trade
from ..services import BrokerService

router = APIRouter(prefix="/api", tags=["broker"])
EXCLUDE_UNSET = {"response_model_exclude_unset": True}


@router.get("/broker/overview", response_model=BrokerOverview, summary="Profile, funds, market status", **EXCLUDE_UNSET)
def overview(svc: BrokerService = Depends(get_broker_service)):
    return svc.overview()


@router.get("/broker/orders", response_model=list[BrokerOrder], summary="Today's Upstox order book", **EXCLUDE_UNSET)
def order_book(svc: BrokerService = Depends(get_broker_service)):
    return svc.order_book()


@router.get("/broker/gtt", response_model=list[GttOrder], summary="GTT (stop-loss / target) orders", **EXCLUDE_UNSET)
def gtt_orders(svc: BrokerService = Depends(get_broker_service)):
    return svc.gtt_orders()


@router.get("/broker/holdings", response_model=list[Holding], summary="Demat holdings, split tool / yours", **EXCLUDE_UNSET)
def holdings(svc: BrokerService = Depends(get_broker_service)):
    return svc.holdings()


@router.get("/broker/positions", response_model=list[Position], summary="Today's positions", **EXCLUDE_UNSET)
def positions(svc: BrokerService = Depends(get_broker_service)):
    return svc.positions()


@router.get("/broker/trades", response_model=list[Trade], summary="Today's fills", **EXCLUDE_UNSET)
def trades(svc: BrokerService = Depends(get_broker_service)):
    return svc.trades()


@router.post("/broker/sync", response_model=SyncResult, summary="Write Upstox's real status into our records", **EXCLUDE_UNSET)
def sync(svc: BrokerService = Depends(get_broker_service)):
    return svc.sync()


@router.get("/broker/tally", response_model=Tally, summary="API checks + reconcile the tool with Upstox", **EXCLUDE_UNSET)
def tally(svc: BrokerService = Depends(get_broker_service)):
    return svc.tally()


@router.get("/tool/positions", response_model=ToolPositions, summary="The tool's own positions with live P&L",
            **EXCLUDE_UNSET)
def tool_positions(svc: BrokerService = Depends(get_broker_service)):
    return svc.tool_positions()
