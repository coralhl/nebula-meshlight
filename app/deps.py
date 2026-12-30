"""Shared FastAPI dependencies for the v1 admin API."""

import jwt
from fastapi import Depends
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
from .utils.tokens import hash_token

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")
agent_bearer = HTTPBearer(auto_error=False)


def get_current_user(
    token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)
) -> models.User:
    """Validate JWT access token and return the current user."""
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

    user = db.get(models.User, uid)
    if not user:
        raise ApiError(
            401,
            "unauthorized",
            "User not found",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def get_current_admin(user: models.User = Depends(get_current_user)) -> models.User:
    """Require an authenticated user with administrator privileges."""
    if not user.is_admin:
        raise ApiError(403, "forbidden", "Admin access required")
    return user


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
