"""Public first-run setup endpoints."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.database import get_db
from app.errors import ApiError
from app.utils.security import hash_password

router = APIRouter()


@router.get("/status", response_model=schemas.SetupStatus)
def setup_status(db: Session = Depends(get_db)):
    """Return first-run setup state without exposing sensitive data."""
    users = db.query(models.User).count()
    cas = db.query(models.CA).count()
    networks = db.query(models.Network).count()
    peers = (
        db.query(models.Node)
        .filter(models.Node.status != "revoked")
        .count()
    )
    lighthouses = (
        db.query(models.Node)
        .filter(
            models.Node.status != "revoked",
            models.Node.is_lighthouse.is_(True),
        )
        .count()
    )
    has_admin = users > 0
    has_ca = cas > 0
    has_network = networks > 0
    has_lighthouse = lighthouses > 0
    return schemas.SetupStatus(
        has_admin=has_admin,
        has_ca=has_ca,
        has_network=has_network,
        has_lighthouse=has_lighthouse,
        needs_setup=not has_admin,
        setup_complete=has_admin and has_ca and has_network and has_lighthouse,
        users=users,
        cas=cas,
        networks=networks,
        peers=peers,
        lighthouses=lighthouses,
    )


@router.post(
    "/admin",
    response_model=schemas.UserOut,
    status_code=status.HTTP_201_CREATED,
)
def create_first_admin(
    payload: schemas.SetupAdminCreate, db: Session = Depends(get_db)
):
    """Create the first administrator; allowed only while no users exist."""
    if db.query(models.User).count() > 0:
        raise ApiError(
            409, "already_initialized", "Administrator already exists"
        )
    user = models.User(
        username=payload.username,
        password_hash=hash_password(payload.password),
        is_admin=True,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(
            409, "already_initialized", "Administrator already exists"
        ) from exc
    db.refresh(user)
    crud.audit.record_event(
        db,
        user=user,
        username=user.username,
        action="setup.create_admin",
        object_type="user",
        object_id=user.id,
        details={"username": user.username},
    )
    return user
