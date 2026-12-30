"""TOTP enrolment, verification and recovery code management."""

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app import models
from app.errors import ApiError
from app.utils.crypto import SecretError, decrypt_secret, encrypt_secret
from app.utils.two_factor import (
    generate_recovery_codes,
    generate_totp_secret,
    hash_recovery_code,
    provisioning_uri,
    verify_totp_code,
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def get_user_totp(db: Session, user_id: int) -> models.UserTotp | None:
    return (
        db.query(models.UserTotp)
        .filter(models.UserTotp.user_id == user_id)
        .first()
    )


def totp_enabled(db: Session, user_id: int) -> bool:
    row = get_user_totp(db, user_id)
    return bool(row and row.confirmed_at is not None)


def remaining_recovery_codes(db: Session, user_id: int) -> int:
    return (
        db.query(models.UserRecoveryCode)
        .filter(
            models.UserRecoveryCode.user_id == user_id,
            models.UserRecoveryCode.used_at.is_(None),
        )
        .count()
    )


def start_setup(
    db: Session, user: models.User
) -> tuple[str, str]:
    existing = get_user_totp(db, user.id)
    if existing and existing.confirmed_at is not None:
        raise ApiError(
            409,
            "two_factor_already_enabled",
            "Two-factor authentication is already enabled",
        )
    secret = generate_totp_secret()
    if existing:
        existing.secret_encrypted = encrypt_secret(secret)
        existing.confirmed_at = None
    else:
        db.add(
            models.UserTotp(
                user_id=user.id,
                secret_encrypted=encrypt_secret(secret),
            )
        )
    db.commit()
    return secret, provisioning_uri(secret, user.username)


def enable_two_factor(
    db: Session, user: models.User, code: str
) -> list[str]:
    row = get_user_totp(db, user.id)
    if not row:
        raise ApiError(
            400,
            "two_factor_setup_required",
            "Start two-factor setup first",
        )
    if row.confirmed_at is not None:
        raise ApiError(
            409,
            "two_factor_already_enabled",
            "Two-factor authentication is already enabled",
        )
    try:
        secret = decrypt_secret(row.secret_encrypted)
    except SecretError as exc:
        raise ApiError(
            500,
            "two_factor_secret_error",
            "Cannot decrypt two-factor secret",
        ) from exc
    if not verify_totp_code(secret, code):
        raise ApiError(400, "invalid_two_factor_code", "Invalid two-factor code")
    row.confirmed_at = _now()
    db.query(models.UserRecoveryCode).filter(
        models.UserRecoveryCode.user_id == user.id
    ).delete()
    codes = generate_recovery_codes()
    for recovery_code in codes:
        db.add(
            models.UserRecoveryCode(
                user_id=user.id,
                code_hash=hash_recovery_code(recovery_code),
            )
        )
    db.commit()
    return codes


def _consume_recovery_code(
    db: Session, user_id: int, code: str
) -> bool:
    code_hash = hash_recovery_code(code)
    row = (
        db.query(models.UserRecoveryCode)
        .filter(
            models.UserRecoveryCode.user_id == user_id,
            models.UserRecoveryCode.code_hash == code_hash,
            models.UserRecoveryCode.used_at.is_(None),
        )
        .with_for_update()
        .first()
    )
    if not row:
        return False
    row.used_at = _now()
    db.commit()
    return True


def verify_second_factor(
    db: Session, user_id: int, code: str
) -> bool:
    row = get_user_totp(db, user_id)
    if not row or row.confirmed_at is None:
        return False
    normalized = str(code or "").strip()
    if not normalized:
        return False
    try:
        secret = decrypt_secret(row.secret_encrypted)
    except SecretError:
        return False
    if verify_totp_code(secret, normalized):
        return True
    return _consume_recovery_code(db, user_id, normalized)


def disable_two_factor(db: Session, user: models.User) -> None:
    row = get_user_totp(db, user.id)
    if row:
        db.delete(row)
    db.query(models.UserRecoveryCode).filter(
        models.UserRecoveryCode.user_id == user.id
    ).delete()
    db.commit()
