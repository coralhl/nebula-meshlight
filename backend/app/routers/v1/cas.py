"""Certificate Authority endpoints for the v1 API."""

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.database import get_db
from app.deps import get_current_admin, require_admin_step_up

router = APIRouter()


@router.get("", response_model=schemas.Page[schemas.CAOut])
def list_cas(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    admin: models.User = Depends(get_current_admin),
):
    items, total = crud.ca.list_cas(db, limit=limit, offset=offset)
    return schemas.Page[schemas.CAOut](
        items=items, total=total, limit=limit, offset=offset
    )


@router.post("", response_model=schemas.CAOut, status_code=status.HTTP_201_CREATED)
def create_ca(
    payload: schemas.CACreate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(get_current_admin),
):
    ca = crud.ca.create_ca(db, payload)
    crud.audit.record_event(
        db,
        user=admin,
        action="ca.create",
        object_type="ca",
        object_id=ca.id,
        details={"name": ca.name},
    )
    return ca


@router.get("/{ca_id}", response_model=schemas.CAOut)
def get_ca(
    ca_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(get_current_admin),
):
    return crud.ca.get_ca(db, ca_id)


@router.delete("/{ca_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_ca(
    ca_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_admin_step_up),
):
    ca = crud.ca.get_ca(db, ca_id)
    crud.ca.delete_ca(db, ca_id)
    crud.audit.record_event(
        db,
        user=admin,
        action="ca.delete",
        object_type="ca",
        object_id=ca_id,
        details={"name": ca.name},
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
