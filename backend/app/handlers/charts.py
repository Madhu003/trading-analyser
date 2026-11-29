"""Stock charts."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from ..dependencies import get_chart_service
from ..models import Chart
from ..services import ChartService

router = APIRouter(prefix="/api", tags=["charts"])


@router.get("/chart/{symbol}", response_model=Chart, response_model_exclude_unset=True,
            summary="Candles + 52W high + trailing stop + this stock's backtest trades (?tf=weekly|daily)")
def chart(symbol: str, tf: str | None = None, svc: ChartService = Depends(get_chart_service)):
    return svc.chart(symbol, tf)
