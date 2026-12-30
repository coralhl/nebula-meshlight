"""Invitation administration endpoints."""

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.database import get_db
from app.deps import get_current_admin

router = APIRouter()


@router.get("", response_model=list[schemas.InvitationOut])
def list_invitations(
    db: Session = Depends(get_db),
    admin: models.User = Depends(get_current_admin),
):
    return crud.invitations.list_invitations(db)


@router.post(
    "",
    response_model=schemas.InvitationSecretOut,
    status_code=status.HTTP_201_CREATED,
)
def create_invitation(
    payload: schemas.InvitationCreate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(get_current_admin),
):
    invitation, token = crud.invitations.create_invitation(db, admin, payload)
    crud.audit.record_event(
        db,
        user=admin,
        action="invitation.create",
        object_type="invitation",
        object_id=invitation.id,
        details={
            "role": invitation.role,
            "network_ids": invitation.network_ids,
            "expires_at": invitation.expires_at.isoformat(),
        },
    )
    base = schemas.InvitationOut.model_validate(invitation).model_dump()
    return schemas.InvitationSecretOut(**base, token=token)


@router.delete("/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_invitation(
    invitation_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(get_current_admin),
):
    crud.invitations.revoke_invitation(db, invitation_id)
    crud.audit.record_event(
        db,
        user=admin,
        action="invitation.revoke",
        object_type="invitation",
        object_id=invitation_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
