
"""Policy endpoints for the v1 API."""

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.database import get_db
from app.deps import require_network_read, require_network_write
from app.schemas import policy as policy_schemas

router = APIRouter()


@router.get("", response_model=schemas.Page[schemas.PolicyOut])
def list_policies(
    network_id: int,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_read),
):
    items, total = crud.policies.list_policies(
        db, network_id, limit=limit, offset=offset
    )
    return schemas.Page[schemas.PolicyOut](
        items=items, total=total, limit=limit, offset=offset
    )


@router.post("/preview", response_model=policy_schemas.PolicyPreviewOut)
def preview_policy(
    network_id: int,
    payload: policy_schemas.PolicyPreviewRequest,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_read),
):
    return crud.policies.preview_policy_impact(db, network_id, payload)


@router.post(
    "", response_model=schemas.PolicyOut, status_code=status.HTTP_201_CREATED
)
def create_policy(
    network_id: int,
    payload: schemas.PolicyCreate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_write),
):
    policy = crud.policies.create_policy(db, network_id, payload)
    crud.audit.record_event(
        db, user=admin, action="policy.create", object_type="policy",
        object_id=policy.id, network_id=network_id,
        details={"name": policy.name, "destination_type": policy.destination_type},
    )
    return policy


@router.patch("/{policy_id}", response_model=schemas.PolicyOut)
def update_policy(
    network_id: int,
    policy_id: int,
    payload: schemas.PolicyUpdate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_write),
):
    policy = crud.policies.update_policy(db, network_id, policy_id, payload)
    crud.audit.record_event(
        db, user=admin, action="policy.update", object_type="policy",
        object_id=policy_id, network_id=network_id,
        details={"name": policy.name, "fields": sorted(payload.model_fields_set)},
    )
    return policy


@router.delete("/{policy_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_policy(
    network_id: int,
    policy_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_write),
):
    crud.policies.delete_policy(db, network_id, policy_id)
    crud.audit.record_event(
        db, user=admin, action="policy.delete", object_type="policy",
        object_id=policy_id, network_id=network_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
