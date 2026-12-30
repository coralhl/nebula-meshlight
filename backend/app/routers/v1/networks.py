"""Network endpoints for the v1 API."""

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.database import get_db
from app.deps import (
    accessible_network_ids,
    get_current_admin,
    get_current_user,
    is_system_admin,
    require_admin_step_up,
    require_network_read,
    require_network_write,
)

router = APIRouter()


@router.get("", response_model=schemas.Page[schemas.NetworkOut])
def list_networks(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: models.User = Depends(get_current_user),
):
    network_ids = (
        None
        if is_system_admin(user)
        else accessible_network_ids(db, user)
    )
    items, total = crud.networks.list_networks(
        db, limit=limit, offset=offset, network_ids=network_ids
    )
    return schemas.Page[schemas.NetworkOut](
        items=items, total=total, limit=limit, offset=offset
    )


@router.post(
    "", response_model=schemas.NetworkOut, status_code=status.HTTP_201_CREATED
)
def create_network(
    payload: schemas.NetworkCreate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(get_current_admin),
):
    network = crud.networks.create_network(db, payload)
    crud.audit.record_event(
        db,
        user=admin,
        action="network.create",
        object_type="network",
        object_id=network.id,
        network_id=network.id,
        details={
            "name": network.name,
            "cidr": network.cidr,
            "dns_domain": network.dns_domain,
        },
    )
    return network


@router.get("/{network_id}", response_model=schemas.NetworkOut)
def get_network(
    network_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_read),
):
    return crud.networks.get_network_or_404(db, network_id)


@router.patch("/{network_id}", response_model=schemas.NetworkOut)
def update_network(
    network_id: int,
    payload: schemas.NetworkUpdate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_write),
):
    network = crud.networks.update_network(db, network_id, payload)
    crud.audit.record_event(
        db,
        user=admin,
        action="network.update",
        object_type="network",
        object_id=network_id,
        network_id=network_id,
        details={"fields": sorted(payload.model_fields_set)},
    )
    return network


@router.delete("/{network_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_network(
    network_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_admin_step_up),
):
    network = crud.networks.get_network_or_404(db, network_id)
    name = network.name
    crud.networks.delete_network(db, network_id)
    crud.audit.record_event(
        db,
        user=admin,
        action="network.delete",
        object_type="network",
        object_id=network_id,
        network_id=network_id,
        details={"name": name},
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{network_id}/status", response_model=schemas.NetworkStatus)
def get_network_status(
    network_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_read),
):
    return crud.networks.network_status(db, network_id)
