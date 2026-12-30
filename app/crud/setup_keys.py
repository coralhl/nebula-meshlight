"""Setup key CRUD logic."""

from datetime import datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models, schemas
from app.crud.common import get_network_or_404, get_scoped_or_404
from app.crud.settings import get_settings
from app.errors import ApiError
from app.utils.tokens import generate_setup_key, hash_token

DEFAULT_SETUP_KEY_TTL = timedelta(hours=24)


def _get_setup_key(
    db: Session, network_id: int, setup_key_id: int
) -> models.SetupKey:
    return get_scoped_or_404(
        db,
        models.SetupKey,
        network_id,
        setup_key_id,
        code="setup_key_not_found",
        detail="Setup key not found",
    )


def _check_default_group(
    db: Session, network_id: int, default_group_id: int | None
) -> None:
    if default_group_id is None:
        return
    group = (
        db.query(models.Group)
        .filter(
            models.Group.id == default_group_id,
            models.Group.network_id == network_id,
        )
        .first()
    )
    if not group:
        raise ApiError(
            400, "group_not_in_network", "Default group not found in network"
        )


def _check_name(
    db: Session, network_id: int, name: str, exclude_id: int | None = None
) -> None:
    query = db.query(models.SetupKey).filter(
        models.SetupKey.network_id == network_id,
        models.SetupKey.name == name,
    )
    if exclude_id is not None:
        query = query.filter(models.SetupKey.id != exclude_id)
    if query.first():
        raise ApiError(
            409, "setup_key_name_conflict", "Setup key with this name already exists"
        )


def list_setup_keys(
    db: Session, network_id: int, *, limit: int, offset: int
) -> tuple[list[models.SetupKey], int]:
    get_network_or_404(db, network_id)
    query = db.query(models.SetupKey).filter(
        models.SetupKey.network_id == network_id
    )
    total = query.count()
    items = (
        query.order_by(models.SetupKey.id).offset(offset).limit(limit).all()
    )
    return items, total


def create_setup_key(
    db: Session,
    network_id: int,
    payload: schemas.SetupKeyCreate,
    admin_id: int,
) -> tuple[models.SetupKey, str]:
    get_network_or_404(db, network_id)
    _check_name(db, network_id, payload.name)
    _check_default_group(db, network_id, payload.default_group_id)

    raw_key = generate_setup_key()
    settings = get_settings(db)
    expires_at = payload.expires_at or (
        datetime.now(timezone.utc)
        + timedelta(hours=settings.default_setup_key_ttl_hours)
    )
    setup_key = models.SetupKey(
        network_id=network_id,
        name=payload.name,
        key_hash=hash_token(raw_key),
        default_group_id=payload.default_group_id,
        reusable=payload.reusable,
        max_uses=payload.max_uses,
        uses=0,
        expires_at=expires_at,
        created_by_id=admin_id,
    )
    db.add(setup_key)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(
            409,
            "setup_key_name_conflict",
            "Setup key with this name already exists",
        ) from exc
    db.refresh(setup_key)
    return setup_key, raw_key


def revoke_setup_key(db: Session, network_id: int, setup_key_id: int) -> None:
    setup_key = _get_setup_key(db, network_id, setup_key_id)
    if setup_key.revoked_at is None:
        setup_key.revoked_at = datetime.now(timezone.utc)
        db.commit()


def purge_setup_key(db: Session, network_id: int, setup_key_id: int) -> None:
    setup_key = _get_setup_key(db, network_id, setup_key_id)
    if setup_key.revoked_at is None:
        raise ApiError(
            409,
            "setup_key_not_revoked",
            "Only revoked setup keys can be deleted permanently",
        )
    db.delete(setup_key)
    db.commit()


def purge_revoked_setup_keys(db: Session, network_id: int) -> int:
    get_network_or_404(db, network_id)
    deleted = (
        db.query(models.SetupKey)
        .filter(
            models.SetupKey.network_id == network_id,
            models.SetupKey.revoked_at.isnot(None),
        )
        .delete(synchronize_session=False)
    )
    db.commit()
    return int(deleted)
