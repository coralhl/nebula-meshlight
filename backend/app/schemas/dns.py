"""DNS record schemas."""

from datetime import datetime

from pydantic import Field, field_validator, model_validator

from .common import (
    ORMModel,
    PatchModel,
    SchemaModel,
    validate_dns_label,
    validate_ipv4,
)


class DnsRecordCreate(SchemaModel):
    name: str = Field(min_length=1, max_length=63)
    peer_id: int | None = Field(default=None, ge=1)
    value: str | None = None
    description: str | None = Field(default=None, max_length=255)

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        return validate_dns_label(value)

    @field_validator("value")
    @classmethod
    def _validate_value(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_ipv4(value)

    @model_validator(mode="after")
    def _validate_exactly_one_target(self) -> "DnsRecordCreate":
        if (self.peer_id is None) == (self.value is None):
            raise ValueError("Exactly one of peer_id or value must be provided")
        return self


class DnsRecordUpdate(PatchModel):
    nullable_fields = frozenset({"peer_id", "value", "description"})

    name: str | None = Field(default=None, min_length=1, max_length=63)
    peer_id: int | None = Field(default=None, ge=1)
    value: str | None = None
    description: str | None = Field(default=None, max_length=255)

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_dns_label(value)

    @field_validator("value")
    @classmethod
    def _validate_value(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_ipv4(value)

    @model_validator(mode="after")
    def _validate_not_both_targets(self) -> "DnsRecordUpdate":
        if self.peer_id is not None and self.value is not None:
            raise ValueError("peer_id and value cannot both be non-null")
        return self


class DnsRecordOut(ORMModel):
    id: int
    network_id: int
    name: str
    fqdn: str
    peer_id: int | None
    value: str | None
    description: str | None
    created_at: datetime
    updated_at: datetime
