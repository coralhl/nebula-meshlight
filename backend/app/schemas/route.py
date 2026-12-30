"""Route schemas."""

import re
from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator, model_validator

from .common import ORMModel, PatchModel, SchemaModel, validate_ipv4_cidr

RouteKind = Literal["subnet", "exit"]


def _validate_any_cidr(value: str) -> str:
    return validate_ipv4_cidr(value, min_prefix=0, max_prefix=32)


class RouteCreate(SchemaModel):
    name: str = Field(min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=255)
    kind: RouteKind
    cidr: str | None = None
    via_peer_id: int = Field(ge=1)
    group_ids: list[int] = Field(default_factory=list)
    enabled: bool = True

    @field_validator("cidr")
    @classmethod
    def _validate_cidr(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _validate_any_cidr(value)

    @field_validator("group_ids")
    @classmethod
    def _validate_group_ids(cls, value: list[int]) -> list[int]:
        if any(group_id < 1 for group_id in value):
            raise ValueError("group_ids must contain positive integers")
        return sorted(set(value))

    @model_validator(mode="after")
    def _validate_kind(self) -> "RouteCreate":
        if self.kind == "subnet":
            if self.cidr is None:
                raise ValueError("Subnet route requires cidr")
            if self.cidr == "0.0.0.0/0":
                raise ValueError("Subnet route cannot be 0.0.0.0/0")
        else:
            if self.cidr is not None:
                raise ValueError("Exit route must have cidr=null")
            if not self.group_ids:
                raise ValueError("Exit route requires at least one distribution group")
        return self


class RouteUpdate(PatchModel):
    nullable_fields = frozenset({"cidr", "description"})

    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=255)
    cidr: str | None = None
    via_peer_id: int | None = Field(default=None, ge=1)
    group_ids: list[int] | None = None
    enabled: bool | None = None
    # Immutable fields are accepted here so the service can return 400 immutable_field.
    kind: str | None = None
    network_id: int | None = None

    @field_validator("cidr")
    @classmethod
    def _validate_cidr(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _validate_any_cidr(value)

    @field_validator("group_ids")
    @classmethod
    def _validate_group_ids(cls, value: list[int] | None) -> list[int] | None:
        if value is None:
            return None
        if any(group_id < 1 for group_id in value):
            raise ValueError("group_ids must contain positive integers")
        return sorted(set(value))


class RouteOut(ORMModel):
    id: int
    network_id: int
    name: str
    description: str | None
    kind: RouteKind
    cidr: str | None
    via_peer_id: int
    group_ids: list[int]
    enabled: bool
    created_at: datetime
    updated_at: datetime
