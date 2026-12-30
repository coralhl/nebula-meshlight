"""Authentication and JWT management for Nebula Meshlight API.

Provides the login endpoint used by both legacy clients and the v1 UI/API.
"""

from fastapi import APIRouter, Depends, Request
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app import crud, models
from app.database import get_db
from app.errors import ApiError
from app.utils.rate_limit import login_rate_limiter
from app.utils.security import create_access_token, verify_password

router = APIRouter()


@router.post("/login")
def login(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    """Authenticate user and generate JWT token.

    Args:
        request: Incoming request (client IP is used for throttling)
        form_data: OAuth2 credentials containing username and password
        db: Database session

    Returns:
        Dictionary with access_token and token_type

    Raises:
        ApiError: If credentials are invalid (401) or throttled (429)
    """
    client_ip = request.client.host if request.client else "unknown"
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
    token = create_access_token(
        {"sub": str(user.id), "username": user.username},
        expires_delta=crud.settings.get_access_token_expire_minutes(db),
        secret_key=crud.settings.get_jwt_secret(db),
    )
    crud.audit.record_event(
        db, user=user, action="auth.login", object_type="user", object_id=user.id
    )
    return {"access_token": token, "token_type": "bearer"}
