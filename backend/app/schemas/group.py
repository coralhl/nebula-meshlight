"""Group schemas."""

from datetime import datetime

from pydantic import Field, field_validator

from .common import ORMModel, PatchModel, SchemaModel, validate_group_name


class GroupCreate(SchemaModel):
    name: str = Field(min_length=1, max_length=63)
    description: str | None = Field(default=None, max_length=255)

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        return validate_group_name(value)


class GroupUpdate(PatchModel):
    nullable_fields = frozenset({"description"})

    name: str | None = Field(default=None, min_length=1, max_length=63)
    description: str | None = Field(default=None, max_length=255)

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_group_name(value)


class GroupOut(ORMModel):
    id: int
    network_id: int
    name: str
    description: str | None
    peer_count: int
    created_at: datetime
    updated_at: datetime
