"""Resource and resource group schemas."""

from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator, model_validator

from .common import (
    ORMModel,
    PatchModel,
    SchemaModel,
    validate_ipv4,
    validate_ipv4_cidr,
)

ResourceKind = Literal["cidr", "ip"]


def normalize_resource_value(kind: str, value: str) -> str:
    if kind == "cidr":
        return validate_ipv4_cidr(
            value, min_prefix=0, max_prefix=32, allow_default=False
        )
    if kind == "ip":
        return validate_ipv4(value)
    raise ValueError("Resource kind must be cidr or ip")


class ResourceGroupCreate(SchemaModel):
    name: str = Field(min_length=1, max_length=63)
    description: str | None = Field(default=None, max_length=255)


class ResourceGroupUpdate(PatchModel):
    nullable_fields = frozenset({"description"})
    name: str | None = Field(default=None, min_length=1, max_length=63)
    description: str | None = Field(default=None, max_length=255)


class ResourceGroupOut(ORMModel):
    id: int
    network_id: int
    name: str
    description: str | None
    resource_count: int
    created_at: datetime
    updated_at: datetime


class ResourceCreate(SchemaModel):
    name: str = Field(min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=255)
    kind: ResourceKind
    value: str
    via_peer_id: int = Field(ge=1)
    resource_group_ids: list[int] = Field(default_factory=list)
    enabled: bool = True

    @field_validator("resource_group_ids")
    @classmethod
    def _validate_group_ids(cls, value: list[int]) -> list[int]:
        if any(group_id < 1 for group_id in value):
            raise ValueError("resource_group_ids must contain positive integers")
        return sorted(set(value))

    @model_validator(mode="after")
    def _validate_value(self) -> "ResourceCreate":
        self.value = normalize_resource_value(self.kind, self.value)
        return self


class ResourceUpdate(PatchModel):
    nullable_fields = frozenset({"description"})
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=255)
    value: str | None = None
    via_peer_id: int | None = Field(default=None, ge=1)
    resource_group_ids: list[int] | None = None
    enabled: bool | None = None
    # Immutable field accepted so the service can return 400 immutable_field.
    kind: str | None = None

    @field_validator("resource_group_ids")
    @classmethod
    def _validate_group_ids(cls, value: list[int] | None) -> list[int] | None:
        if value is None:
            return None
        if any(group_id < 1 for group_id in value):
            raise ValueError("resource_group_ids must contain positive integers")
        return sorted(set(value))


class ResourceOut(ORMModel):
    id: int
    network_id: int
    name: str
    description: str | None
    kind: ResourceKind
    value: str
    via_peer_id: int
    resource_group_ids: list[int]
    enabled: bool
    created_at: datetime
    updated_at: datetime
