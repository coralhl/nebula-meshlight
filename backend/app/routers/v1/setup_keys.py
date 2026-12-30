
"""Setup key endpoints for the v1 API."""

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.database import get_db
from app.deps import require_network_read, require_network_write

router = APIRouter()


@router.get("", response_model=schemas.Page[schemas.SetupKeyOut])
def list_setup_keys(
    network_id: int,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_read),
):
    items, total = crud.setup_keys.list_setup_keys(
        db, network_id, limit=limit, offset=offset
    )
    return schemas.Page[schemas.SetupKeyOut](
        items=items, total=total, limit=limit, offset=offset
    )


@router.post(
    "",
    response_model=schemas.SetupKeySecretOut,
    status_code=status.HTTP_201_CREATED,
)
def create_setup_key(
    network_id: int,
    payload: schemas.SetupKeyCreate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_write),
):
    setup_key, raw_key = crud.setup_keys.create_setup_key(
        db, network_id, payload, admin.id
    )
    crud.audit.record_event(
        db,
        user=admin,
        action="setup_key.create",
        object_type="setup_key",
        object_id=setup_key.id,
        network_id=network_id,
        details={
            "name": setup_key.name,
            "default_group_id": setup_key.default_group_id,
            "reusable": setup_key.reusable,
            "max_uses": setup_key.max_uses,
        },
    )
    base = schemas.SetupKeyOut.model_validate(setup_key).model_dump()
    return schemas.SetupKeySecretOut(**base, key=raw_key)


@router.post(
    "/purge-revoked",
    response_model=schemas.SetupKeyPurgeOut,
)
def purge_revoked_setup_keys(
    network_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_write),
):
    deleted = crud.setup_keys.purge_revoked_setup_keys(db, network_id)
    crud.audit.record_event(
        db,
        user=admin,
        action="setup_key.purge_revoked",
        object_type="setup_key",
        network_id=network_id,
        details={"deleted": deleted},
    )
    return schemas.SetupKeyPurgeOut(deleted=deleted)


@router.delete("/{setup_key_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_setup_key(
    network_id: int,
    setup_key_id: int,
    permanent: bool = Query(default=False),
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_write),
):
    if permanent:
        crud.setup_keys.purge_setup_key(db, network_id, setup_key_id)
        action = "setup_key.purge"
    else:
        crud.setup_keys.revoke_setup_key(db, network_id, setup_key_id)
        action = "setup_key.revoke"
    crud.audit.record_event(
        db,
        user=admin,
        action=action,
        object_type="setup_key",
        object_id=setup_key_id,
        network_id=network_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
