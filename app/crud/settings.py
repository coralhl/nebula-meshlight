"""System settings CRUD logic and runtime overrides."""

from sqlalchemy.orm import Session

from app import models, schemas
from app.config import ACCESS_TOKEN_EXPIRE_MINUTES, SECRET_KEY
from app.utils import nebula as nebula_utils
from app.utils.crypto import SecretError, decrypt_secret, encrypt_secret

SETTINGS_ID = 1
_OVERRIDE_FIELDS = (
    "external_url",
    "default_setup_key_ttl_hours",
    "agent_poll_interval_seconds",
    "peer_cert_valid_days",
    "access_token_expire_minutes",
    "nebula_bin",
    "nebula_cert_bin",
)


def _apply_runtime(settings: models.SystemSettings) -> None:
    nebula_utils.apply_binary_overrides(
        settings.nebula_bin, settings.nebula_cert_bin
    )


def get_settings(db: Session) -> models.SystemSettings:
    settings = db.get(models.SystemSettings, SETTINGS_ID)
    if not settings:
        settings = models.SystemSettings(id=SETTINGS_ID)
        db.add(settings)
        db.commit()
        db.refresh(settings)
    _apply_runtime(settings)
    return settings


def update_settings(
    db: Session, payload: schemas.SystemSettingsUpdate
) -> models.SystemSettings:
    settings = get_settings(db)
    if "secret_key" in payload.model_fields_set:
        if payload.secret_key is None:
            settings.secret_key_encrypted = None
        else:
            settings.secret_key_encrypted = encrypt_secret(payload.secret_key)
    for field in _OVERRIDE_FIELDS:
        if field in payload.model_fields_set:
            setattr(settings, field, getattr(payload, field))
    db.commit()
    db.refresh(settings)
    _apply_runtime(settings)
    return settings


def serialize_settings(
    settings: models.SystemSettings,
) -> schemas.SystemSettingsOut:
    return schemas.SystemSettingsOut(
        external_url=settings.external_url,
        default_setup_key_ttl_hours=settings.default_setup_key_ttl_hours,
        agent_poll_interval_seconds=settings.agent_poll_interval_seconds,
        peer_cert_valid_days=settings.peer_cert_valid_days,
        updated_at=settings.updated_at,
        secret_key_source=(
            "settings" if settings.secret_key_encrypted else "env"
        ),
        access_token_expire_minutes=(
            settings.access_token_expire_minutes
            if settings.access_token_expire_minutes is not None
            else ACCESS_TOKEN_EXPIRE_MINUTES
        ),
        access_token_expire_minutes_source=(
            "settings"
            if settings.access_token_expire_minutes is not None
            else "env"
        ),
        nebula_bin=settings.nebula_bin or nebula_utils.ENV_NEBULA_BIN,
        nebula_bin_source="settings" if settings.nebula_bin else "env",
        nebula_cert_bin=(
            settings.nebula_cert_bin or nebula_utils.ENV_NEBULA_CERT_BIN
        ),
        nebula_cert_bin_source=(
            "settings" if settings.nebula_cert_bin else "env"
        ),
    )


def get_jwt_secret(db: Session) -> str:
    settings = get_settings(db)
    if settings.secret_key_encrypted:
        try:
            return decrypt_secret(settings.secret_key_encrypted)
        except SecretError as exc:
            raise RuntimeError("Cannot decrypt SECRET_KEY from settings") from exc
    return SECRET_KEY


def get_access_token_expire_minutes(db: Session) -> int:
    settings = get_settings(db)
    if settings.access_token_expire_minutes is not None:
        return settings.access_token_expire_minutes
    return ACCESS_TOKEN_EXPIRE_MINUTES
