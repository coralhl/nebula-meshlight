
"""DNS record endpoints for the v1 API."""

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.database import get_db
from app.deps import require_network_read, require_network_write

router = APIRouter()


@router.get("", response_model=schemas.Page[schemas.DnsRecordOut])
def list_dns_records(
    network_id: int,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_read),
):
    items, total = crud.dns_records.list_dns_records(
        db, network_id, limit=limit, offset=offset
    )
    return schemas.Page[schemas.DnsRecordOut](
        items=items, total=total, limit=limit, offset=offset
    )


@router.post(
    "",
    response_model=schemas.DnsRecordOut,
    status_code=status.HTTP_201_CREATED,
)
def create_dns_record(
    network_id: int,
    payload: schemas.DnsRecordCreate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_write),
):
    record = crud.dns_records.create_dns_record(db, network_id, payload)
    crud.audit.record_event(
        db, user=admin, action="dns_record.create", object_type="dns_record",
        object_id=record.id, network_id=network_id,
        details={"name": record.name, "fqdn": record.fqdn},
    )
    return record


@router.patch("/{record_id}", response_model=schemas.DnsRecordOut)
def update_dns_record(
    network_id: int,
    record_id: int,
    payload: schemas.DnsRecordUpdate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_write),
):
    record = crud.dns_records.update_dns_record(
        db, network_id, record_id, payload
    )
    crud.audit.record_event(
        db, user=admin, action="dns_record.update", object_type="dns_record",
        object_id=record_id, network_id=network_id,
        details={"name": record.name, "fqdn": record.fqdn},
    )
    return record


@router.delete("/{record_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_dns_record(
    network_id: int,
    record_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_write),
):
    crud.dns_records.delete_dns_record(db, network_id, record_id)
    crud.audit.record_event(
        db, user=admin, action="dns_record.delete", object_type="dns_record",
        object_id=record_id, network_id=network_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
