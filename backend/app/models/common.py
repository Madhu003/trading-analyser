from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class ApiModel(BaseModel):
    """Base for responses: typed known fields, and any extra fields are passed through unchanged."""

    model_config = ConfigDict(extra="allow")


class Health(ApiModel):
    status: str


class Me(ApiModel):
    uid: str
    email: str
    name: str | None = None
    provider: str | None = None
