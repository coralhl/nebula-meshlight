"""Network schemas."""

from datetime import datetime

from pydantic import Field, field_validator

from .common import (
    ORMModel,
    PatchModel,
    SchemaModel,
    validate_dns_domain,
    validate_overlay_cidr,
)


class NetworkCreate(SchemaModel):
    name: str = Field(min_length=1, max_length=64)
    cidr: str
    ca_id: int = Field(ge=1)
    dns_domain: str | None = None

    @field_validator("cidr")
    @classmethod
    def _validate_cidr(cls, value: str) -> str:
        return validate_overlay_cidr(value)

    @field_validator("dns_domain")
    @classmethod
    def _validate_dns_domain(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_dns_domain(value)


class NetworkUpdate(PatchModel):
    nullable_fields = frozenset({"dns_domain"})

    name: str | None = Field(default=None, min_length=1, max_length=64)
    dns_domain: str | None = None
    # Immutable fields are accepted here so the service can return 400 immutable_field.
    cidr: str | None = None
    ca_id: int | None = Field(default=None, ge=1)

    @field_validator("dns_domain")
    @classmethod
    def _validate_dns_domain(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_dns_domain(value)


class NetworkOut(ORMModel):
    id: int
    name: str
    cidr: str
    ca_id: int
    dns_domain: str | None
    state_version: int
    created_at: datetime
    updated_at: datetime
