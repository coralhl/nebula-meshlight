"""User and role administration endpoints."""

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.database import get_db
from app.deps import get_current_admin

router = APIRouter()


@router.get("", response_model=list[schemas.UserOut])
def list_users(
    db: Session = Depends(get_db),
    admin: models.User = Depends(get_current_admin),
):
    return crud.users.list_users(db)


@router.patch("/{user_id}", response_model=schemas.UserOut)
def update_user(
    user_id: int,
    payload: schemas.UserUpdate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(get_current_admin),
):
    user = crud.users.update_user(db, admin, user_id, payload)
    crud.audit.record_event(
        db,
        user=admin,
        action="user.update",
        object_type="user",
        object_id=user.id,
        details={
            "username": user.username,
            "role": user.role,
            "fields": sorted(payload.model_fields_set),
        },
    )
    return user


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(
    user_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(get_current_admin),
):
    user = crud.users.get_user_or_404(db, user_id)
    username = user.username
    crud.users.delete_user(db, admin, user_id)
    crud.audit.record_event(
        db,
        user=admin,
        action="user.delete",
        object_type="user",
        object_id=user_id,
        details={"username": username},
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
