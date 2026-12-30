"""Authentication response schemas."""

from pydantic import BaseModel

from .common import ORMModel


class UserOut(ORMModel):
    id: int
    username: str
    is_admin: bool


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
