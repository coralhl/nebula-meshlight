
"""Resource and resource-group endpoints for the v1 API."""

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.database import get_db
from app.deps import require_network_read, require_network_write

router = APIRouter()
groups_router = APIRouter()


@router.get("", response_model=schemas.Page[schemas.ResourceOut])
def list_resources(
    network_id: int,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_read),
):
    items, total = crud.resources.list_resources(
        db, network_id, limit=limit, offset=offset
    )
    return schemas.Page[schemas.ResourceOut](
        items=items, total=total, limit=limit, offset=offset
    )


@router.post(
    "",
    response_model=schemas.ResourceOut,
    status_code=status.HTTP_201_CREATED,
)
def create_resource(
    network_id: int,
    payload: schemas.ResourceCreate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_write),
):
    resource = crud.resources.create_resource(db, network_id, payload)
    crud.audit.record_event(
        db, user=admin, action="resource.create", object_type="resource",
        object_id=resource.id, network_id=network_id,
        details={"name": resource.name, "kind": resource.kind, "value": resource.value},
    )
    return resource


@router.patch("/{resource_id}", response_model=schemas.ResourceOut)
def update_resource(
    network_id: int,
    resource_id: int,
    payload: schemas.ResourceUpdate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_write),
):
    resource = crud.resources.update_resource(
        db, network_id, resource_id, payload
    )
    crud.audit.record_event(
        db, user=admin, action="resource.update", object_type="resource",
        object_id=resource_id, network_id=network_id,
        details={"name": resource.name, "fields": sorted(payload.model_fields_set)},
    )
    return resource


@router.delete("/{resource_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_resource(
    network_id: int,
    resource_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_write),
):
    crud.resources.delete_resource(db, network_id, resource_id)
    crud.audit.record_event(
        db, user=admin, action="resource.delete", object_type="resource",
        object_id=resource_id, network_id=network_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@groups_router.get("", response_model=schemas.Page[schemas.ResourceGroupOut])
def list_resource_groups(
    network_id: int,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_read),
):
    items, total = crud.resources.list_resource_groups(
        db, network_id, limit=limit, offset=offset
    )
    return schemas.Page[schemas.ResourceGroupOut](
        items=items, total=total, limit=limit, offset=offset
    )


@groups_router.post(
    "",
    response_model=schemas.ResourceGroupOut,
    status_code=status.HTTP_201_CREATED,
)
def create_resource_group(
    network_id: int,
    payload: schemas.ResourceGroupCreate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_write),
):
    group = crud.resources.create_resource_group(db, network_id, payload)
    crud.audit.record_event(
        db, user=admin, action="resource_group.create", object_type="resource_group",
        object_id=group.id, network_id=network_id, details={"name": group.name},
    )
    return group


@groups_router.patch(
    "/{group_id}", response_model=schemas.ResourceGroupOut
)
def update_resource_group(
    network_id: int,
    group_id: int,
    payload: schemas.ResourceGroupUpdate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_write),
):
    group = crud.resources.update_resource_group(
        db, network_id, group_id, payload
    )
    crud.audit.record_event(
        db, user=admin, action="resource_group.update", object_type="resource_group",
        object_id=group_id, network_id=network_id,
        details={"name": group.name, "fields": sorted(payload.model_fields_set)},
    )
    return group


@groups_router.delete("/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_resource_group(
    network_id: int,
    group_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_write),
):
    crud.resources.delete_resource_group(db, network_id, group_id)
    crud.audit.record_event(
        db, user=admin, action="resource_group.delete", object_type="resource_group",
        object_id=group_id, network_id=network_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
