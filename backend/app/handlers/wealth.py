"""Family wealth dashboard: equity / debt / mutual funds per person, and the totals."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends

from ..dependencies import get_wealth_service
from ..services import WealthService

router = APIRouter(prefix="/api/wealth", tags=["wealth"])


@router.get("", summary="Entries, people and totals (Madhu / Meena × equity / debt / mutual funds), with live Upstox holdings")
def dashboard(svc: WealthService = Depends(get_wealth_service)) -> dict[str, Any]:
    return svc.dashboard()


@router.post("/items", summary="Add an entry {owner, category: equity|debt|mf, name, value, invested?, note?}")
def add(item: dict[str, Any] = Body(...), svc: WealthService = Depends(get_wealth_service)) -> dict[str, Any]:
    return svc.add(item)


@router.put("/items/{item_id}", summary="Change an entry")
def update(item_id: int, item: dict[str, Any] = Body(...), svc: WealthService = Depends(get_wealth_service)) -> dict[str, Any]:
    return svc.update(item_id, item)


@router.delete("/items/{item_id}", summary="Delete an entry")
def delete(item_id: int, svc: WealthService = Depends(get_wealth_service)) -> dict[str, Any]:
    return svc.delete(item_id)


@router.put("/settings", summary="People on the dashboard and whose equity includes the Upstox holdings")
def save_settings(body: dict[str, Any] = Body(...), svc: WealthService = Depends(get_wealth_service)) -> dict[str, Any]:
    return svc.save_settings(body)
