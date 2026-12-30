"""System settings schemas."""

from datetime import datetime
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, field_validator

from .common import ORMModel, PatchModel

SettingSource = Literal["env", "settings"]


def _validate_external_url(value: str) -> str:
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("external_url must be an http(s) URL")
    return value.rstrip("/")


class SystemSettingsOut(ORMModel):
    external_url: str | None
    default_setup_key_ttl_hours: int
    agent_poll_interval_seconds: int
    peer_cert_valid_days: int
    updated_at: datetime

    # Effective values and their source (.env or settings)
    secret_key_source: SettingSource
    access_token_expire_minutes: int
    access_token_expire_minutes_source: SettingSource
    nebula_bin: str
    nebula_bin_source: SettingSource
    nebula_cert_bin: str
    nebula_cert_bin_source: SettingSource


class SystemSettingsUpdate(PatchModel):
    nullable_fields = frozenset(
        {
            "external_url",
            "secret_key",
            "access_token_expire_minutes",
            "nebula_bin",
            "nebula_cert_bin",
        }
    )

    external_url: str | None = Field(default=None, max_length=255)
    default_setup_key_ttl_hours: int | None = Field(default=None, ge=1, le=720)
    agent_poll_interval_seconds: int | None = Field(default=None, ge=1, le=3600)
    peer_cert_valid_days: int | None = Field(default=None, ge=1, le=3650)
    secret_key: str | None = Field(default=None, min_length=32, max_length=512)
    access_token_expire_minutes: int | None = Field(
        default=None, ge=1, le=525600
    )
    nebula_bin: str | None = Field(default=None, min_length=1, max_length=255)
    nebula_cert_bin: str | None = Field(default=None, min_length=1, max_length=255)

    @field_validator("external_url")
    @classmethod
    def _validate_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _validate_external_url(value)
