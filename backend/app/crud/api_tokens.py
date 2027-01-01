"""API token lifecycle and authentication."""

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app import models, schemas
from app.errors import ApiError
from app.utils.tokens import generate_api_token, hash_token

MAX_ACTIVE_TOKENS_PER_USER = 20


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def list_tokens(db: Session, user_id: int) -> list[models.ApiToken]:
    return (
        db.query(models.ApiToken)
        .filter(models.ApiToken.user_id == user_id)
        .order_by(models.ApiToken.id.desc())
        .all()
    )


def create_token(
    db: Session, user: models.User, payload: schemas.ApiTokenCreate
) -> tuple[models.ApiToken, str]:
    active = (
        db.query(models.ApiToken)
        .filter(
            models.ApiToken.user_id == user.id,
            models.ApiToken.revoked_at.is_(None),
        )
        .count()
    )
    if active >= MAX_ACTIVE_TOKENS_PER_USER:
        raise ApiError(
            409,
            "too_many_api_tokens",
            "Too many active API tokens",
        )
    raw = generate_api_token()
    now = _now()
    token = models.ApiToken(
        user_id=user.id,
        name=payload.name,
        token_hash=hash_token(raw),
        created_at=now,
        expires_at=now + timedelta(days=payload.expires_in_days),
    )
    db.add(token)
    db.commit()
    db.refresh(token)
    return token, raw


def revoke_token(db: Session, user_id: int, token_id: int) -> None:
    token = (
        db.query(models.ApiToken)
        .filter(
            models.ApiToken.id == token_id,
            models.ApiToken.user_id == user_id,
        )
        .first()
    )
    if not token:
        raise ApiError(404, "api_token_not_found", "API token not found")
    if token.revoked_at is None:
        token.revoked_at = _now()
        db.commit()


def delete_token(db: Session, user_id: int, token_id: int) -> str:
    token = (
        db.query(models.ApiToken)
        .filter(
            models.ApiToken.id == token_id,
            models.ApiToken.user_id == user_id,
        )
        .first()
    )
    if not token:
        raise ApiError(404, "api_token_not_found", "API token not found")
    name = token.name
    db.delete(token)
    db.commit()
    return name


def authenticate_token(
    db: Session, raw_token: str
) -> models.User | None:
    token = (
        db.query(models.ApiToken)
        .filter(models.ApiToken.token_hash == hash_token(raw_token))
        .first()
    )
    if not token or token.revoked_at is not None:
        return None
    if _as_utc(token.expires_at) <= _now():
        return None
    user = db.get(models.User, token.user_id)
    if not user:
        return None
    token.last_used_at = _now()
    db.commit()
    return user
