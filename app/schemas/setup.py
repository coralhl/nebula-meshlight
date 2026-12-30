"""Setup wizard schemas."""

from pydantic import BaseModel, Field


class SetupStatus(BaseModel):
    has_admin: bool
    has_ca: bool
    has_network: bool
    has_lighthouse: bool
    needs_setup: bool
    setup_complete: bool
    users: int
    cas: int
    networks: int
    peers: int
    lighthouses: int


class SetupAdminCreate(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=8, max_length=72)
