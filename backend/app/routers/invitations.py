"""Public invitation acceptance endpoints."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app import crud, schemas
from app.database import get_db

router = APIRouter()


@router.get("/{token}", response_model=schemas.InvitationPublicInfo)
def get_invitation(token: str, db: Session = Depends(get_db)):
    return crud.invitations.public_invitation_info(db, token)


@router.post(
    "/{token}/accept",
    response_model=schemas.UserOut,
    status_code=status.HTTP_201_CREATED,
)
def accept_invitation(
    token: str,
    payload: schemas.InvitationAccept,
    db: Session = Depends(get_db),
):
    user = crud.invitations.accept_invitation(db, token, payload)
    crud.audit.record_event(
        db,
        user=user,
        action="invitation.accept",
        object_type="user",
        object_id=user.id,
        details={"username": user.username, "role": user.role},
    )
    return user
