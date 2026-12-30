"""User and per-network permission management."""

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app import models, schemas
from app.deps import ROLE_SYSTEM_ADMIN, effective_role
from app.errors import ApiError


def _validate_network_ids(db: Session, network_ids: list[int]) -> list[int]:
    unique = sorted(set(network_ids))
    if not unique:
        return []
    existing = {
        row[0]
        for row in db.query(models.Network.id)
        .filter(models.Network.id.in_(unique))
        .all()
    }
    missing = [network_id for network_id in unique if network_id not in existing]
    if missing:
        raise ApiError(
            400,
            "network_not_found",
            f"Network not found: {missing[0]}",
        )
    return unique


def _system_admin_count(db: Session) -> int:
    return (
        db.query(models.User)
        .filter(
            or_(
                models.User.is_admin.is_(True),
                models.User.role == ROLE_SYSTEM_ADMIN,
            )
        )
        .count()
    )


def list_users(db: Session) -> list[models.User]:
    return db.query(models.User).order_by(models.User.id).all()


def get_user_or_404(db: Session, user_id: int) -> models.User:
    user = db.get(models.User, user_id)
    if not user:
        raise ApiError(404, "user_not_found", "User not found")
    return user


def _set_user_network_ids(
    db: Session, user: models.User, network_ids: list[int]
) -> None:
    wanted = set(network_ids)
    current = {permission.network_id: permission for permission in user.permissions}
    for network_id, permission in current.items():
        if network_id not in wanted:
            db.delete(permission)
    for network_id in wanted:
        if network_id not in current:
            db.add(
                models.UserNetworkPermission(
                    user_id=user.id, network_id=network_id
                )
            )


def update_user(
    db: Session,
    actor: models.User,
    user_id: int,
    payload: schemas.UserUpdate,
) -> models.User:
    user = get_user_or_404(db, user_id)
    fields = payload.model_fields_set
    if payload.role is not None and "role" in fields:
        new_role = payload.role
        if effective_role(user) == ROLE_SYSTEM_ADMIN and new_role != ROLE_SYSTEM_ADMIN:
            if user.id == actor.id:
                raise ApiError(
                    400, "cannot_demote_self", "Cannot demote your own account"
                )
            if _system_admin_count(db) <= 1:
                raise ApiError(
                    400,
                    "last_system_admin",
                    "At least one system administrator is required",
                )
        user.role = new_role
        user.is_admin = new_role == ROLE_SYSTEM_ADMIN
    if effective_role(user) == ROLE_SYSTEM_ADMIN:
        _set_user_network_ids(db, user, [])
    elif "network_ids" in fields and payload.network_ids is not None:
        network_ids = _validate_network_ids(db, payload.network_ids)
        _set_user_network_ids(db, user, network_ids)
    db.commit()
    db.refresh(user)
    return user


def delete_user(
    db: Session, actor: models.User, user_id: int
) -> None:
    user = get_user_or_404(db, user_id)
    if user.id == actor.id:
        raise ApiError(400, "cannot_delete_self", "Cannot delete your own account")
    if effective_role(user) == ROLE_SYSTEM_ADMIN and _system_admin_count(db) <= 1:
        raise ApiError(
            400,
            "last_system_admin",
            "At least one system administrator is required",
        )
    db.delete(user)
    db.commit()
