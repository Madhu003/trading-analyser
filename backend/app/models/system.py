from __future__ import annotations

from .common import ApiModel


class StorageStatus(ApiModel):
    type: str
    connected: bool
    keep_runs: int
    path: str
    size_mb: float
    runs: int
    orders: int
    tool_positions: int
    price_rows: int
    universe: int


class UpstoxStatus(ApiModel):
    configured: bool
    connected: bool
    user_name: str | None = None
    user_id: str | None = None
    email: str | None = None
    token_issued_at: str | None = None
    token_expires_at: str | None = None
    token_source: str | None = None   # login | env
    error: str | None = None


class LoginUrl(ApiModel):
    url: str
