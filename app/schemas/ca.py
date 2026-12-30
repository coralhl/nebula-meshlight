"""Certificate Authority schemas."""

from datetime import datetime

from pydantic import Field

from .common import ORMModel, SchemaModel


class CACreate(SchemaModel):
    name: str = Field(min_length=1, max_length=64)
    valid_days: int = Field(default=3650, ge=1, le=36500)


class CAOut(ORMModel):
    id: int
    name: str
    crt: str
    fingerprint: str
    valid_until: datetime | None
    created_at: datetime
