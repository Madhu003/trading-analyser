"""Health, settings defaults and database status."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from ..dependencies import get_system_service
from ..models import Health, Me, StorageStatus
from ..services import SystemService

public_router = APIRouter(prefix="/api", tags=["system"])
router = APIRouter(prefix="/api", tags=["system"])


@public_router.get("/health", response_model=Health)
def health():
    return {"status": "ok"}


@router.get("/me", response_model=Me, summary="The signed-in user")
def me(request: Request):
    u = request.state.user
    return {"uid": u.uid, "email": u.email, "name": u.name, "provider": u.provider}


@router.get("/settings", response_model=dict[str, Any], summary="Defaults from config.yaml (no secrets)")
def settings(svc: SystemService = Depends(get_system_service)):
    return svc.settings()


@router.get("/storage/status", response_model=StorageStatus, summary="Database (SQLite file) location and row counts")
def storage_status(svc: SystemService = Depends(get_system_service)):
    return svc.storage()
