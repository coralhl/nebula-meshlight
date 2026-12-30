"""Schemas for users, network permissions and invitations."""

from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator

from .auth import UserRole
from .common import ORMModel, SchemaModel


class UserUpdate(SchemaModel):
    role: UserRole | None = None
    network_ids: list[int] | None = Field(default=None, max_length=200)

    @field_validator("network_ids")
    @classmethod
    def _validate_network_ids(
        cls, value: list[int] | None
    ) -> list[int] | None:
        if value is None:
            return None
        if any(item < 1 for item in value):
            raise ValueError("network_ids must contain positive integers")
        if len(set(value)) != len(value):
            raise ValueError("network_ids must not contain duplicates")
        return value


class InvitationCreate(SchemaModel):
    role: UserRole = "viewer"
    network_ids: list[int] = Field(default_factory=list, max_length=200)
    expires_in_hours: int = Field(default=168, ge=1, le=720)

    @field_validator("network_ids")
    @classmethod
    def _validate_network_ids(cls, value: list[int]) -> list[int]:
        if any(item < 1 for item in value):
            raise ValueError("network_ids must contain positive integers")
        if len(set(value)) != len(value):
            raise ValueError("network_ids must not contain duplicates")
        return value


class InvitationOut(ORMModel):
    id: int
    role: UserRole
    network_ids: list[int] = Field(default_factory=list)
    created_at: datetime
    expires_at: datetime
    used_at: datetime | None
    revoked_at: datetime | None


class InvitationSecretOut(InvitationOut):
    token: str


class NetworkBrief(SchemaModel):
    id: int
    name: str


class InvitationPublicInfo(SchemaModel):
    role: UserRole
    networks: list[NetworkBrief]
    expires_at: datetime


class InvitationAccept(SchemaModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=8, max_length=72)
