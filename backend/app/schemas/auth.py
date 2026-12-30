"""Authentication response schemas."""

from typing import Literal

from pydantic import BaseModel, Field

from .common import ORMModel, SchemaModel

UserRole = Literal["system_admin", "network_admin", "viewer"]


class UserOut(ORMModel):
    id: int
    username: str
    is_admin: bool
    role: UserRole
    network_ids: list[int] = Field(default_factory=list)
    totp_enabled: bool = False


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class LoginMfaResponse(BaseModel):
    mfa_required: bool = True
    pending_token: str
    token_type: str = "bearer"


class TwoFactorVerifyRequest(SchemaModel):
    pending_token: str = Field(min_length=10, max_length=4096)
    code: str = Field(min_length=4, max_length=64)


class TwoFactorSetupResponse(BaseModel):
    secret: str
    otpauth_uri: str


class TwoFactorEnableRequest(SchemaModel):
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class TwoFactorEnableResponse(BaseModel):
    totp_enabled: bool = True
    recovery_codes: list[str]


class TwoFactorStatusResponse(BaseModel):
    totp_enabled: bool
    recovery_codes_remaining: int


class StepUpRequest(SchemaModel):
    password: str = Field(min_length=1, max_length=128)
    code: str | None = Field(default=None, max_length=64)


class StepUpResponse(BaseModel):
    step_up_token: str
    expires_in_seconds: int
