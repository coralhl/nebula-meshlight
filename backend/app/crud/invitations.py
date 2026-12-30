"""One-time invitation workflow."""

from datetime import datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models, schemas
from app.deps import ROLE_SYSTEM_ADMIN
from app.errors import ApiError
from app.utils.security import hash_password
from app.utils.tokens import generate_invitation_token, hash_token


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _existing_network_ids(db: Session, network_ids: list[int]) -> list[int]:
    if not network_ids:
        return []
    existing = {
        row[0]
        for row in db.query(models.Network.id)
        .filter(models.Network.id.in_(network_ids))
        .all()
    }
    return sorted(existing)


def _validate_network_ids(db: Session, network_ids: list[int]) -> list[int]:
    unique = sorted(set(network_ids))
    if not unique:
        return []
    existing = _existing_network_ids(db, unique)
    missing = [network_id for network_id in unique if network_id not in existing]
    if missing:
        raise ApiError(
            400,
            "network_not_found",
            f"Network not found: {missing[0]}",
        )
    return unique


def list_invitations(db: Session) -> list[models.Invitation]:
    return (
        db.query(models.Invitation)
        .order_by(models.Invitation.created_at.desc(), models.Invitation.id.desc())
        .all()
    )


def create_invitation(
    db: Session, actor: models.User, payload: schemas.InvitationCreate
) -> tuple[models.Invitation, str]:
    role = payload.role
    network_ids = (
        []
        if role == ROLE_SYSTEM_ADMIN
        else _validate_network_ids(db, payload.network_ids)
    )
    token = generate_invitation_token()
    now = _now()
    invitation = models.Invitation(
        token_hash=hash_token(token),
        role=role,
        network_ids=network_ids,
        created_by_id=actor.id,
        created_at=now,
        expires_at=now + timedelta(hours=payload.expires_in_hours),
    )
    db.add(invitation)
    db.commit()
    db.refresh(invitation)
    return invitation, token


def get_invitation_or_404(db: Session, invitation_id: int) -> models.Invitation:
    invitation = db.get(models.Invitation, invitation_id)
    if not invitation:
        raise ApiError(404, "invitation_not_found", "Invitation not found")
    return invitation


def revoke_invitation(db: Session, invitation_id: int) -> models.Invitation:
    invitation = get_invitation_or_404(db, invitation_id)
    if invitation.used_at is not None:
        raise ApiError(409, "invitation_used", "Invitation was already used")
    if invitation.revoked_at is None:
        invitation.revoked_at = _now()
        db.commit()
        db.refresh(invitation)
    return invitation


def _get_valid_invitation(
    db: Session, token: str, *, lock: bool = False
) -> models.Invitation:
    query = db.query(models.Invitation).filter(
        models.Invitation.token_hash == hash_token(token)
    )
    if lock:
        query = query.with_for_update()
    invitation = query.first()
    if not invitation:
        raise ApiError(404, "invitation_not_found", "Invitation not found")
    if invitation.used_at is not None or invitation.revoked_at is not None:
        raise ApiError(410, "invitation_invalid", "Invitation is no longer valid")
    if _as_utc(invitation.expires_at) <= _now():
        raise ApiError(410, "invitation_expired", "Invitation has expired")
    return invitation


def public_invitation_info(
    db: Session, token: str
) -> schemas.InvitationPublicInfo:
    invitation = _get_valid_invitation(db, token)
    network_ids = _existing_network_ids(db, list(invitation.network_ids or []))
    networks = (
        db.query(models.Network)
        .filter(models.Network.id.in_(network_ids))
        .order_by(models.Network.name)
        .all()
        if network_ids
        else []
    )
    return schemas.InvitationPublicInfo(
        role=invitation.role,
        networks=[
            schemas.NetworkBrief(id=network.id, name=network.name)
            for network in networks
        ],
        expires_at=invitation.expires_at,
    )


def accept_invitation(
    db: Session, token: str, payload: schemas.InvitationAccept
) -> models.User:
    invitation = _get_valid_invitation(db, token, lock=True)
    existing = (
        db.query(models.User)
        .filter(models.User.username == payload.username)
        .first()
    )
    if existing:
        raise ApiError(409, "username_taken", "Username is already taken")
    network_ids = _existing_network_ids(
        db, list(invitation.network_ids or [])
    )
    user = models.User(
        username=payload.username,
        password_hash=hash_password(payload.password),
        role=invitation.role,
        is_admin=invitation.role == ROLE_SYSTEM_ADMIN,
    )
    db.add(user)
    try:
        db.flush()
        if invitation.role != ROLE_SYSTEM_ADMIN:
            for network_id in network_ids:
                db.add(
                    models.UserNetworkPermission(
                        user_id=user.id, network_id=network_id
                    )
                )
        invitation.used_at = _now()
        invitation.used_by_id = user.id
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(409, "username_taken", "Username is already taken") from exc
    db.refresh(user)
    return user
