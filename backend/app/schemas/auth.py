"""Authentication response schemas."""

from typing import Literal

from pydantic import BaseModel, Field

from .common import ORMModel

UserRole = Literal["system_admin", "network_admin", "viewer"]


class UserOut(ORMModel):
    id: int
    username: str
    is_admin: bool
    role: UserRole
    network_ids: list[int] = Field(default_factory=list)


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
