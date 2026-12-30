
"""Group endpoints for the v1 API."""

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.database import get_db
from app.deps import require_network_read, require_network_write

router = APIRouter()


@router.get("", response_model=schemas.Page[schemas.GroupOut])
def list_groups(
    network_id: int,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_read),
):
    items, total = crud.groups.list_groups(
        db, network_id, limit=limit, offset=offset
    )
    return schemas.Page[schemas.GroupOut](
        items=items, total=total, limit=limit, offset=offset
    )


@router.post(
    "", response_model=schemas.GroupOut, status_code=status.HTTP_201_CREATED
)
def create_group(
    network_id: int,
    payload: schemas.GroupCreate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_write),
):
    group = crud.groups.create_group(db, network_id, payload)
    crud.audit.record_event(
        db, user=admin, action="group.create", object_type="group",
        object_id=group.id, network_id=network_id, details={"name": group.name},
    )
    return group


@router.patch("/{group_id}", response_model=schemas.GroupOut)
def update_group(
    network_id: int,
    group_id: int,
    payload: schemas.GroupUpdate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_write),
):
    group = crud.groups.update_group(db, network_id, group_id, payload)
    crud.audit.record_event(
        db, user=admin, action="group.update", object_type="group",
        object_id=group_id, network_id=network_id,
        details={"fields": sorted(payload.model_fields_set)},
    )
    return group


@router.delete("/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_group(
    network_id: int,
    group_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_write),
):
    crud.groups.delete_group(db, network_id, group_id)
    crud.audit.record_event(
        db, user=admin, action="group.delete", object_type="group",
        object_id=group_id, network_id=network_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
