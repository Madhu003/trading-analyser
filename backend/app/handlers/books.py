"""Bookkeeping, order tracker and storage manager."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends

from ..dependencies import get_books_service, get_reports_service, get_storage_service, get_tracker_service
from ..services import BooksService, ReportsService, StorageService, TrackerService

router = APIRouter(prefix="/api", tags=["books"])


@router.get("/books", summary="Closed app trades + manual entries, with P&L summary (?start=&end= dates)")
def books(start: str | None = None, end: str | None = None, mode: str = "live",
          svc: BooksService = Depends(get_books_service)) -> dict[str, Any]:
    return svc.books(start, end, mode)


@router.post("/books", summary="Add an entry (trade, charge, income, deposit, withdrawal)")
def add_entry(entry: dict[str, Any] = Body(...), svc: BooksService = Depends(get_books_service)) -> dict[str, Any]:
    return svc.add(entry)


@router.delete("/books/{entry_id}", summary="Delete an entry you added")
def delete_entry(entry_id: int, svc: BooksService = Depends(get_books_service)) -> dict[str, Any]:
    return svc.delete(entry_id)


@router.get("/reports", summary="Ledger, positions, P&L and trades from this app's own transactions (?start=&end=&mode=)")
def reports(start: str | None = None, end: str | None = None, mode: str = "live",
            svc: ReportsService = Depends(get_reports_service)) -> dict[str, Any]:
    return svc.reports(start, end, mode)


@router.get("/tracker", summary="Every order placed from the app and where it is now")
def tracker(svc: TrackerService = Depends(get_tracker_service)) -> dict[str, Any]:
    return svc.orders()


@router.get("/storage/usage", summary="What takes space in the database")
def usage(svc: StorageService = Depends(get_storage_service)) -> dict[str, Any]:
    return svc.usage()


@router.post("/storage/clear", summary="Delete a data group: runs | ema | prices (body: {what, keep_latest})")
def clear(body: dict[str, Any] = Body(...), svc: StorageService = Depends(get_storage_service)) -> dict[str, Any]:
    return svc.clear(str(body.get("what") or ""), bool(body.get("keep_latest")))


@router.delete("/runs/{run_id}", summary="Delete one saved 52-week backtest run")
def delete_run(run_id: int, svc: StorageService = Depends(get_storage_service)) -> dict[str, Any]:
    return svc.delete_run(run_id)
