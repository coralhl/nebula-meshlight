"""Certificate Authority CRUD logic."""

from datetime import datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models, schemas
from app.errors import ApiError
from app.crud.settings import get_settings
from app.utils.certs import cert_fingerprint
from app.utils.crypto import encrypt_secret
from app.utils.nebula import NebulaError, ca_init


def _ensure_fingerprint(ca: models.CA) -> models.CA:
    if not ca.fingerprint and ca.crt:
        ca.fingerprint = cert_fingerprint(ca.crt)
    return ca


def list_cas(
    db: Session, *, limit: int, offset: int
) -> tuple[list[models.CA], int]:
    """Return a page of CAs with computed fingerprints for legacy rows."""
    query = db.query(models.CA)
    total = query.count()
    items = [
        _ensure_fingerprint(ca)
        for ca in query.order_by(models.CA.id).offset(offset).limit(limit).all()
    ]
    return items, total


def get_ca(db: Session, ca_id: int) -> models.CA:
    ca = db.get(models.CA, ca_id)
    if not ca:
        raise ApiError(404, "ca_not_found", "CA not found")
    return _ensure_fingerprint(ca)


def create_ca(db: Session, payload: schemas.CACreate) -> models.CA:
    if db.query(models.CA).filter(models.CA.name == payload.name).first():
        raise ApiError(409, "ca_name_conflict", "CA with this name already exists")

    get_settings(db)
    try:
        result = ca_init(payload.name, payload.valid_days)
    except NebulaError as exc:
        raise ApiError(400, "certificate_error", str(exc)) from exc

    valid_until = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(
        days=payload.valid_days
    )
    ca = models.CA(
        name=payload.name,
        crt=result["crt"],
        key_encrypted=encrypt_secret(result["key"]),
        fingerprint=cert_fingerprint(result["crt"]),
        valid_until=valid_until,
    )
    db.add(ca)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(
            409, "ca_name_conflict", "CA with this name already exists"
        ) from exc
    db.refresh(ca)
    return ca


def delete_ca(db: Session, ca_id: int) -> None:
    ca = get_ca(db, ca_id)
    networks_count = (
        db.query(models.Network).filter(models.Network.ca_id == ca_id).count()
    )
    nodes_count = (
        db.query(models.Node).filter(models.Node.ca_id == ca_id).count()
    )
    if networks_count or nodes_count:
        raise ApiError(409, "ca_in_use", "CA is used by a network or peer")
    db.delete(ca)
    db.commit()
