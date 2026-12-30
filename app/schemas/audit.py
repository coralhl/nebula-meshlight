"""Audit event schemas."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from .common import ORMModel


class AuditEventOut(ORMModel):
    id: int
    created_at: datetime
    user_id: int | None
    username: str | None
    action: str
    object_type: str
    object_id: int | None
    network_id: int | None
    details: dict[str, Any] | None


class AuditEventPage(BaseModel):
    items: list[AuditEventOut]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=500)
    offset: int = Field(ge=0)
