"""Shared FastAPI dependencies for the v1 admin API."""

import jwt
from fastapi import Depends, Request
from fastapi.security import (
    HTTPAuthorizationCredentials,
    HTTPBearer,
    OAuth2PasswordBearer,
)
from sqlalchemy.orm import Session

from . import models
from .crud.settings import (
    get_access_token_expire_minutes,
    get_jwt_secret,
)
from .database import get_db
from .errors import ApiError
from .utils.security import ALGORITHM
from .utils.tokens import API_TOKEN_PREFIX, hash_token

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")
agent_bearer = HTTPBearer(auto_error=False)


def get_current_user(
    token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)
) -> models.User:
    """Validate a JWT access token or API token and return the current user."""
    if token.startswith(API_TOKEN_PREFIX):
        from datetime import datetime, timezone

        api_token = (
            db.query(models.ApiToken)
            .filter(models.ApiToken.token_hash == hash_token(token))
            .first()
        )
        if (
            not api_token
            or api_token.revoked_at is not None
            or (
                api_token.expires_at.replace(tzinfo=timezone.utc)
                if api_token.expires_at.tzinfo is None
                else api_token.expires_at.astimezone(timezone.utc)
            )
            <= datetime.now(timezone.utc)
        ):
            raise ApiError(
                401,
                "unauthorized",
                "Invalid API token",
                headers={"WWW-Authenticate": "Bearer"},
            )
        user = db.get(models.User, api_token.user_id)
        if not user:
            raise ApiError(
                401,
                "unauthorized",
                "User not found",
                headers={"WWW-Authenticate": "Bearer"},
            )
        api_token.last_used_at = datetime.now(timezone.utc)
        db.commit()
        return user

    try:
        payload = jwt.decode(
            token, get_jwt_secret(db), algorithms=[ALGORITHM]
        )
        uid = int(payload.get("sub"))
    except Exception as exc:
        raise ApiError(
            401,
            "unauthorized",
            "Invalid token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    if payload.get("purpose") in ("mfa_pending", "step_up"):
        raise ApiError(
            401,
            "unauthorized",
            "Invalid token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = db.get(models.User, uid)
    if not user:
        raise ApiError(
            401,
            "unauthorized",
            "User not found",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


ROLE_SYSTEM_ADMIN = "system_admin"
ROLE_NETWORK_ADMIN = "network_admin"
ROLE_VIEWER = "viewer"
USER_ROLES = frozenset(
    {ROLE_SYSTEM_ADMIN, ROLE_NETWORK_ADMIN, ROLE_VIEWER}
)


def effective_role(user: models.User) -> str:
    """Resolve the role, keeping legacy is_admin users as system admins."""
    if user.is_admin or user.role == ROLE_SYSTEM_ADMIN:
        return ROLE_SYSTEM_ADMIN
    if user.role in USER_ROLES:
        return user.role
    return ROLE_VIEWER


def is_system_admin(user: models.User) -> bool:
    return effective_role(user) == ROLE_SYSTEM_ADMIN


def get_current_admin(user: models.User = Depends(get_current_user)) -> models.User:
    """Require an authenticated system administrator."""
    if not is_system_admin(user):
        raise ApiError(403, "forbidden", "Admin access required")
    return user


def accessible_network_ids(db: Session, user: models.User) -> set[int]:
    if is_system_admin(user):
        return {
            row[0]
            for row in db.query(models.Network.id).all()
        }
    return {
        permission.network_id for permission in user.permissions
    }


def has_network_access(
    db: Session,
    user: models.User,
    network_id: int,
    *,
    write: bool = False,
) -> bool:
    role = effective_role(user)
    if role == ROLE_SYSTEM_ADMIN:
        return True
    if role == ROLE_VIEWER and write:
        return False
    return (
        db.query(models.UserNetworkPermission.id)
        .filter(
            models.UserNetworkPermission.user_id == user.id,
            models.UserNetworkPermission.network_id == network_id,
        )
        .first()
        is not None
    )


def require_network_read(
    network_id: int,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> models.User:
    if not has_network_access(db, user, network_id, write=False):
        raise ApiError(403, "forbidden", "Network access required")
    return user


def require_network_write(
    network_id: int,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> models.User:
    if not has_network_access(db, user, network_id, write=True):
        raise ApiError(403, "forbidden", "Network write access required")
    return user


STEP_UP_HEADER = "X-Step-Up-Token"


def check_step_up(request: Request, user: models.User, db: Session) -> None:
    """Require a valid, short-lived step-up token for the current user."""
    token = request.headers.get(STEP_UP_HEADER)
    if not token:
        raise ApiError(
            403, "step_up_required", "Step-up authentication required"
        )
    try:
        payload = jwt.decode(
            token, get_jwt_secret(db), algorithms=[ALGORITHM]
        )
        if payload.get("purpose") != "step_up":
            raise ValueError("wrong purpose")
        if int(payload.get("sub")) != user.id:
            raise ValueError("wrong user")
    except Exception as exc:  # noqa: BLE001
        raise ApiError(
            403,
            "step_up_required",
            "Step-up token is invalid or expired",
        ) from exc


def require_step_up_user(
    request: Request,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> models.User:
    check_step_up(request, user, db)
    return user


def require_admin_step_up(
    request: Request,
    admin: models.User = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> models.User:
    check_step_up(request, admin, db)
    return admin


def require_network_write_step_up(
    request: Request,
    admin: models.User = Depends(require_network_write),
    db: Session = Depends(get_db),
) -> models.User:
    check_step_up(request, admin, db)
    return admin


def get_current_agent(
    credentials: HTTPAuthorizationCredentials | None = Depends(agent_bearer),
    db: Session = Depends(get_db),
) -> models.Node:
    """Authenticate an agent by its bearer token and return the peer."""
    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials
    ):
        raise ApiError(
            401,
            "unauthorized",
            "Agent token required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    peer = (
        db.query(models.Node)
        .filter(models.Node.agent_token_hash == hash_token(credentials.credentials))
        .first()
    )
    if not peer:
        raise ApiError(
            401,
            "unauthorized",
            "Invalid agent token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if peer.status == "revoked":
        raise ApiError(403, "peer_revoked", "Peer is revoked")
    if peer.status == "disabled":
        raise ApiError(403, "peer_disabled", "Peer is disabled")
    return peer
