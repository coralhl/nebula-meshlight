"""Setup key schemas."""

from datetime import datetime, timedelta, timezone

from pydantic import AwareDatetime, Field, model_validator

from .common import ORMModel, SchemaModel

SETUP_KEY_TTL_MAX = timedelta(days=365)


class SetupKeyCreate(SchemaModel):
    name: str = Field(min_length=1, max_length=128)
    default_group_id: int | None = Field(default=None, ge=1)
    reusable: bool = False
    max_uses: int | None = Field(default=None, ge=1)
    expires_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def _validate_rules(self) -> "SetupKeyCreate":
        if not self.reusable and self.max_uses is not None:
            raise ValueError("max_uses is only allowed for reusable keys")
        if self.expires_at is not None:
            now = datetime.now(timezone.utc)
            if self.expires_at <= now:
                raise ValueError("expires_at must be in the future")
            if self.expires_at > now + SETUP_KEY_TTL_MAX:
                raise ValueError("expires_at cannot be more than 365 days ahead")
        return self


class SetupKeyOut(ORMModel):
    id: int
    network_id: int
    name: str
    default_group_id: int | None
    reusable: bool
    max_uses: int | None
    uses: int
    expires_at: datetime
    revoked_at: datetime | None
    created_at: datetime


class SetupKeySecretOut(SetupKeyOut):
    key: str


class SetupKeyPurgeOut(SchemaModel):
    deleted: int
