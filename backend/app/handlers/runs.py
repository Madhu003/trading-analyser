"""Run the screen + backtest; read the latest / older runs."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from ..dependencies import get_run_service
from ..models import RunListItem, RunRequest, RunResult
from ..services import RunService

router = APIRouter(prefix="/api", tags=["runs"])
EXCLUDE_UNSET = {"response_model_exclude_unset": True}


@router.post("/run", response_model=RunResult, summary="Screen + backtest; body = settings to override", **EXCLUDE_UNSET)
def run(req: RunRequest, svc: RunService = Depends(get_run_service)):
    return svc.run(req.overrides)


@router.get("/results/latest", response_model=RunResult, summary="Latest saved run", **EXCLUDE_UNSET)
def latest(svc: RunService = Depends(get_run_service)):
    return svc.latest()


@router.get("/results/{run_id}", response_model=RunResult, summary="One saved run", **EXCLUDE_UNSET)
def result_by_id(run_id: int, svc: RunService = Depends(get_run_service)):
    return svc.get(run_id)


@router.get("/runs", response_model=list[RunListItem], summary="Run history (newest first)", **EXCLUDE_UNSET)
def runs(limit: int = 50, svc: RunService = Depends(get_run_service)):
    return svc.history(limit)
