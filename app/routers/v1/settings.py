"""System settings endpoints for the v1 API."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.database import get_db
from app.deps import get_current_admin

router = APIRouter()


@router.get("", response_model=schemas.SystemSettingsOut)
def get_settings(
    db: Session = Depends(get_db),
    admin: models.User = Depends(get_current_admin),
):
    return crud.settings.serialize_settings(crud.settings.get_settings(db))


@router.patch("", response_model=schemas.SystemSettingsOut)
def update_settings(
    payload: schemas.SystemSettingsUpdate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(get_current_admin),
):
    settings = crud.settings.update_settings(db, payload)
    crud.audit.record_event(
        db,
        user=admin,
        action="settings.update",
        object_type="settings",
        details={"fields": sorted(payload.model_fields_set)},
    )
    return crud.settings.serialize_settings(settings)
