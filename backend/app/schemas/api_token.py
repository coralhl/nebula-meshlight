"""API token management schemas."""

from datetime import datetime

from pydantic import Field

from .common import ORMModel, SchemaModel


class ApiTokenCreate(SchemaModel):
    name: str = Field(min_length=1, max_length=64)
    expires_in_days: int = Field(default=90, ge=1, le=3650)


class ApiTokenOut(ORMModel):
    id: int
    name: str
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None
    last_used_at: datetime | None


class ApiTokenSecretOut(ApiTokenOut):
    token: str
