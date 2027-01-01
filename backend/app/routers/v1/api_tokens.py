"""API token management endpoints for the current user."""

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.database import get_db
from app.deps import get_current_user, require_step_up_user

router = APIRouter()


@router.get("", response_model=list[schemas.ApiTokenOut])
def list_api_tokens(
    db: Session = Depends(get_db),
    user: models.User = Depends(get_current_user),
):
    return crud.api_tokens.list_tokens(db, user.id)


@router.post(
    "",
    response_model=schemas.ApiTokenSecretOut,
    status_code=status.HTTP_201_CREATED,
)
def create_api_token(
    payload: schemas.ApiTokenCreate,
    db: Session = Depends(get_db),
    user: models.User = Depends(require_step_up_user),
):
    token, raw = crud.api_tokens.create_token(db, user, payload)
    crud.audit.record_event(
        db,
        user=user,
        action="api_token.create",
        object_type="api_token",
        object_id=token.id,
        details={"name": token.name, "expires_at": token.expires_at.isoformat()},
    )
    base = schemas.ApiTokenOut.model_validate(token).model_dump()
    return schemas.ApiTokenSecretOut(**base, token=raw)


@router.delete("/{token_id}/permanent", status_code=status.HTTP_204_NO_CONTENT)
def delete_api_token(
    token_id: int,
    db: Session = Depends(get_db),
    user: models.User = Depends(require_step_up_user),
):
    name = crud.api_tokens.delete_token(db, user.id, token_id)
    crud.audit.record_event(
        db,
        user=user,
        action="api_token.delete",
        object_type="api_token",
        object_id=token_id,
        details={"name": name},
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/{token_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_api_token(
    token_id: int,
    db: Session = Depends(get_db),
    user: models.User = Depends(require_step_up_user),
):
    crud.api_tokens.revoke_token(db, user.id, token_id)
    crud.audit.record_event(
        db,
        user=user,
        action="api_token.revoke",
        object_type="api_token",
        object_id=token_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
