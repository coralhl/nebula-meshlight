"""System settings endpoints for the v1 API."""

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.database import get_db
from app.deps import check_step_up, get_current_admin

router = APIRouter()


@router.get("", response_model=schemas.SystemSettingsOut)
def get_settings(
    db: Session = Depends(get_db),
    admin: models.User = Depends(get_current_admin),
):
    return crud.settings.serialize_settings(crud.settings.get_settings(db))


@router.patch("", response_model=schemas.SystemSettingsOut)
def update_settings(
    request: Request,
    payload: schemas.SystemSettingsUpdate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(get_current_admin),
):
    if "secret_key" in payload.model_fields_set:
        current = crud.settings.get_settings(db)
        changing_secret = (
            payload.secret_key is not None
            or current.secret_key_encrypted is not None
        )
        if changing_secret:
            check_step_up(request, admin, db)
    settings = crud.settings.update_settings(db, payload)
    crud.audit.record_event(
        db,
        user=admin,
        action="settings.update",
        object_type="settings",
        details={"fields": sorted(payload.model_fields_set)},
    )
    return crud.settings.serialize_settings(settings)
