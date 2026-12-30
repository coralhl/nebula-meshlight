"""DNS record CRUD logic."""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models, schemas
from app.crud.common import (
    bump_state_version,
    get_network_or_404,
    get_scoped_or_404,
)
from app.errors import ApiError


def _get_record(
    db: Session, network_id: int, record_id: int
) -> models.DnsRecord:
    return get_scoped_or_404(
        db,
        models.DnsRecord,
        network_id,
        record_id,
        code="dns_record_not_found",
        detail="DNS record not found",
    )


def _check_name_conflict(
    db: Session,
    network_id: int,
    name: str,
    exclude_record_id: int | None = None,
) -> None:
    record_query = db.query(models.DnsRecord).filter(
        models.DnsRecord.network_id == network_id,
        models.DnsRecord.name == name,
    )
    if exclude_record_id is not None:
        record_query = record_query.filter(
            models.DnsRecord.id != exclude_record_id
        )
    if record_query.first():
        raise ApiError(
            409, "dns_name_conflict", "DNS name already exists in the network"
        )

    peer_query = db.query(models.Node).filter(
        models.Node.network_id == network_id,
        models.Node.dns_name == name,
        models.Node.status != "revoked",
    )
    if peer_query.first():
        raise ApiError(
            409, "dns_name_conflict", "DNS name already exists in the network"
        )


def _validate_peer(db: Session, network_id: int, peer_id: int) -> None:
    peer = (
        db.query(models.Node)
        .filter(
            models.Node.id == peer_id,
            models.Node.network_id == network_id,
            models.Node.status != "revoked",
        )
        .first()
    )
    if not peer:
        raise ApiError(
            400, "peer_not_in_network", "Peer not found in network"
        )


def list_dns_records(
    db: Session, network_id: int, *, limit: int, offset: int
) -> tuple[list[models.DnsRecord], int]:
    get_network_or_404(db, network_id)
    query = db.query(models.DnsRecord).filter(
        models.DnsRecord.network_id == network_id
    )
    total = query.count()
    items = (
        query.order_by(models.DnsRecord.id).offset(offset).limit(limit).all()
    )
    return items, total


def create_dns_record(
    db: Session, network_id: int, payload: schemas.DnsRecordCreate
) -> models.DnsRecord:
    network = get_network_or_404(db, network_id)
    if not network.dns_domain:
        raise ApiError(
            400, "dns_domain_not_set", "Network DNS domain is not configured"
        )
    _check_name_conflict(db, network_id, payload.name)
    if payload.peer_id is not None:
        _validate_peer(db, network_id, payload.peer_id)

    record = models.DnsRecord(
        network_id=network_id,
        name=payload.name,
        peer_id=payload.peer_id,
        value=payload.value,
        description=payload.description,
    )
    db.add(record)
    bump_state_version(network)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(
            409, "dns_name_conflict", "DNS name already exists in the network"
        ) from exc
    db.refresh(record)
    return record


def update_dns_record(
    db: Session,
    network_id: int,
    record_id: int,
    payload: schemas.DnsRecordUpdate,
) -> models.DnsRecord:
    record = _get_record(db, network_id, record_id)
    network = get_network_or_404(db, network_id)
    changes = payload.model_dump(exclude_unset=True)

    final_name = changes.get("name", record.name)
    if final_name != record.name:
        _check_name_conflict(
            db, network_id, final_name, exclude_record_id=record_id
        )

    final_peer_id = changes.get("peer_id", record.peer_id)
    final_value = changes.get("value", record.value)
    if (final_peer_id is None) == (final_value is None):
        raise ApiError(
            422,
            "validation_error",
            "Validation failed",
            fields={
                "peer_id": "Exactly one of peer_id or value must be provided"
            },
        )
    if final_peer_id is not None:
        _validate_peer(db, network_id, final_peer_id)

    record.name = final_name
    record.peer_id = final_peer_id
    record.value = final_value
    if "description" in changes:
        record.description = changes["description"]

    bump_state_version(network)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(
            409, "dns_name_conflict", "DNS name already exists in the network"
        ) from exc
    db.refresh(record)
    return record


def delete_dns_record(db: Session, network_id: int, record_id: int) -> None:
    record = _get_record(db, network_id, record_id)
    network = get_network_or_404(db, network_id)
    bump_state_version(network)
    db.delete(record)
    db.commit()
