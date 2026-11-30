"""Health, settings defaults and database status."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from ..dependencies import get_system_service
from ..models import Health, StorageStatus
from ..services import SystemService

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health", response_model=Health)
def health():
    return {"status": "ok"}


@router.get("/settings", response_model=dict[str, Any], summary="Defaults from config.yaml (no secrets)")
def settings(svc: SystemService = Depends(get_system_service)):
    return svc.settings()


@router.get("/storage/status", response_model=StorageStatus, summary="Database (Supabase) location and row counts")
def storage_status(svc: SystemService = Depends(get_system_service)):
    return svc.storage()
