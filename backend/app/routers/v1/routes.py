
"""Route endpoints for the v1 API."""

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.database import get_db
from app.deps import require_network_read, require_network_write

router = APIRouter()


@router.get("", response_model=schemas.Page[schemas.RouteOut])
def list_routes(
    network_id: int,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_read),
):
    items, total = crud.routes.list_routes(
        db, network_id, limit=limit, offset=offset
    )
    return schemas.Page[schemas.RouteOut](
        items=items, total=total, limit=limit, offset=offset
    )


@router.post(
    "", response_model=schemas.RouteOut, status_code=status.HTTP_201_CREATED
)
def create_route(
    network_id: int,
    payload: schemas.RouteCreate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_write),
):
    route = crud.routes.create_route(db, network_id, payload)
    crud.audit.record_event(
        db, user=admin, action="route.create", object_type="route",
        object_id=route.id, network_id=network_id,
        details={"name": route.name, "kind": route.kind},
    )
    return route


@router.patch("/{route_id}", response_model=schemas.RouteOut)
def update_route(
    network_id: int,
    route_id: int,
    payload: schemas.RouteUpdate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_write),
):
    route = crud.routes.update_route(db, network_id, route_id, payload)
    crud.audit.record_event(
        db, user=admin, action="route.update", object_type="route",
        object_id=route_id, network_id=network_id,
        details={"name": route.name, "fields": sorted(payload.model_fields_set)},
    )
    return route


@router.delete("/{route_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_route(
    network_id: int,
    route_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_write),
):
    crud.routes.delete_route(db, network_id, route_id)
    crud.audit.record_event(
        db, user=admin, action="route.delete", object_type="route",
        object_id=route_id, network_id=network_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
