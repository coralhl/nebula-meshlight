"""Authentication and JWT management for Nebula Meshlight API.

Provides the login endpoint used by both legacy clients and the v1 UI/API,
including the two-step TOTP challenge.
"""

import jwt
from fastapi import APIRouter, Depends, Request
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.config import ALGORITHM
from app.database import get_db
from app.errors import ApiError
from app.utils.rate_limit import login_rate_limiter, two_factor_rate_limiter
from app.utils.security import create_access_token, verify_password

router = APIRouter()

PENDING_TOKEN_MINUTES = 5


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _issue_access_token(db: Session, user: models.User) -> str:
    return create_access_token(
        {"sub": str(user.id), "username": user.username},
        expires_delta=crud.settings.get_access_token_expire_minutes(db),
        secret_key=crud.settings.get_jwt_secret(db),
    )


@router.post("/login")
def login(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    """Authenticate user, or return a pending 2FA challenge."""
    client_ip = _client_ip(request)
    blocked, retry_after = login_rate_limiter.is_blocked(client_ip)
    if blocked:
        raise ApiError(
            429,
            "rate_limited",
            "Too many failed login attempts",
            headers={"Retry-After": str(retry_after)},
        )

    user = (
        db.query(models.User).filter(models.User.username == form_data.username).first()
    )
    if not user or not verify_password(form_data.password, user.password_hash):
        login_rate_limiter.record_failure(client_ip)
        raise ApiError(401, "unauthorized", "Invalid credentials")
    login_rate_limiter.reset(client_ip)

    if crud.totp.totp_enabled(db, user.id):
        pending = create_access_token(
            {
                "sub": str(user.id),
                "username": user.username,
                "purpose": "mfa_pending",
            },
            expires_delta=PENDING_TOKEN_MINUTES,
            secret_key=crud.settings.get_jwt_secret(db),
        )
        return {
            "mfa_required": True,
            "pending_token": pending,
            "token_type": "bearer",
        }

    token = _issue_access_token(db, user)
    crud.audit.record_event(
        db, user=user, action="auth.login", object_type="user", object_id=user.id
    )
    return {"access_token": token, "token_type": "bearer"}


@router.post("/2fa/verify")
def verify_two_factor(
    request: Request,
    payload: schemas.TwoFactorVerifyRequest,
    db: Session = Depends(get_db),
):
    """Complete login with a TOTP code or a one-time recovery code."""
    key = f"twofa:{_client_ip(request)}"
    blocked, retry_after = two_factor_rate_limiter.is_blocked(key)
    if blocked:
        raise ApiError(
            429,
            "rate_limited",
            "Too many failed two-factor attempts",
            headers={"Retry-After": str(retry_after)},
        )
    try:
        decoded = jwt.decode(
            payload.pending_token,
            crud.settings.get_jwt_secret(db),
            algorithms=[ALGORITHM],
        )
        if decoded.get("purpose") != "mfa_pending":
            raise ValueError("not a pending 2FA token")
        user_id = int(decoded.get("sub"))
    except Exception as exc:  # noqa: BLE001
        raise ApiError(
            401,
            "invalid_pending_token",
            "Pending login token is invalid or expired",
        ) from exc

    user = db.get(models.User, user_id)
    if not user or not crud.totp.totp_enabled(db, user.id):
        raise ApiError(
            401,
            "invalid_pending_token",
            "Pending login token is invalid or expired",
        )
    if not crud.totp.verify_second_factor(db, user.id, payload.code):
        two_factor_rate_limiter.record_failure(key)
        raise ApiError(
            401,
            "invalid_two_factor_code",
            "Invalid two-factor code",
        )
    two_factor_rate_limiter.reset(key)
    token = _issue_access_token(db, user)
    crud.audit.record_event(
        db,
        user=user,
        action="auth.login",
        object_type="user",
        object_id=user.id,
        details={"mfa": True},
    )
    return {"access_token": token, "token_type": "bearer"}
