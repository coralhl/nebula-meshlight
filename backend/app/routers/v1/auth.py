"""Current user, two-factor management and step-up reauth endpoints."""

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.database import get_db
from app.deps import get_current_user, require_step_up_user
from app.errors import ApiError
from app.utils.rate_limit import two_factor_rate_limiter
from app.utils.security import create_access_token, verify_password

router = APIRouter()

STEP_UP_EXPIRES_MINUTES = 5
STEP_UP_EXPIRES_SECONDS = STEP_UP_EXPIRES_MINUTES * 60


@router.get("/me", response_model=schemas.UserOut)
def me(
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> models.User:
    """Return the authenticated user."""
    return user


@router.get("/2fa/status", response_model=schemas.TwoFactorStatusResponse)
def two_factor_status(
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return schemas.TwoFactorStatusResponse(
        totp_enabled=crud.totp.totp_enabled(db, user.id),
        recovery_codes_remaining=crud.totp.remaining_recovery_codes(
            db, user.id
        ),
    )


@router.post("/2fa/setup", response_model=schemas.TwoFactorSetupResponse)
def setup_two_factor(
    db: Session = Depends(get_db),
    user: models.User = Depends(get_current_user),
):
    secret, uri = crud.totp.start_setup(db, user)
    return schemas.TwoFactorSetupResponse(secret=secret, otpauth_uri=uri)


@router.post("/2fa/enable", response_model=schemas.TwoFactorEnableResponse)
def enable_two_factor(
    payload: schemas.TwoFactorEnableRequest,
    db: Session = Depends(get_db),
    user: models.User = Depends(get_current_user),
):
    codes = crud.totp.enable_two_factor(db, user, payload.code)
    crud.audit.record_event(
        db,
        user=user,
        action="auth.2fa_enabled",
        object_type="user",
        object_id=user.id,
    )
    return schemas.TwoFactorEnableResponse(recovery_codes=codes)


@router.post("/2fa/disable", response_model=schemas.TwoFactorStatusResponse)
def disable_two_factor(
    db: Session = Depends(get_db),
    user: models.User = Depends(require_step_up_user),
):
    crud.totp.disable_two_factor(db, user)
    crud.audit.record_event(
        db,
        user=user,
        action="auth.2fa_disabled",
        object_type="user",
        object_id=user.id,
    )
    return schemas.TwoFactorStatusResponse(
        totp_enabled=False, recovery_codes_remaining=0
    )


@router.post("/step-up", response_model=schemas.StepUpResponse)
def step_up(
    request: Request,
    payload: schemas.StepUpRequest,
    db: Session = Depends(get_db),
    user: models.User = Depends(get_current_user),
):
    client_ip = request.client.host if request.client else "unknown"
    key = f"stepup:{client_ip}:{user.id}"
    blocked, retry_after = two_factor_rate_limiter.is_blocked(key)
    if blocked:
        raise ApiError(
            429,
            "rate_limited",
            "Too many failed step-up attempts",
            headers={"Retry-After": str(retry_after)},
        )
    if not verify_password(payload.password, user.password_hash):
        two_factor_rate_limiter.record_failure(key)
        raise ApiError(401, "invalid_credentials", "Invalid credentials")
    if crud.totp.totp_enabled(db, user.id):
        if not payload.code:
            raise ApiError(
                400, "two_factor_required", "Two-factor code required"
            )
        if not crud.totp.verify_second_factor(db, user.id, payload.code):
            two_factor_rate_limiter.record_failure(key)
            raise ApiError(
                401, "invalid_two_factor_code", "Invalid two-factor code"
            )
    two_factor_rate_limiter.reset(key)
    token = create_access_token(
        {
            "sub": str(user.id),
            "username": user.username,
            "purpose": "step_up",
        },
        expires_delta=STEP_UP_EXPIRES_MINUTES,
        secret_key=crud.settings.get_jwt_secret(db),
    )
    crud.audit.record_event(
        db,
        user=user,
        action="auth.step_up",
        object_type="user",
        object_id=user.id,
    )
    return schemas.StepUpResponse(
        step_up_token=token, expires_in_seconds=STEP_UP_EXPIRES_SECONDS
    )
