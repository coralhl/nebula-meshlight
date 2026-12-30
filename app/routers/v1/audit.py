"""Audit log endpoints for the v1 API."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.database import get_db
from app.deps import get_current_admin

router = APIRouter()


@router.get("", response_model=schemas.AuditEventPage)
def list_audit_events(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    network_id: int | None = Query(default=None, ge=1),
    action: str | None = Query(default=None, max_length=64),
    object_type: str | None = Query(default=None, max_length=32),
    username: str | None = Query(default=None, max_length=64),
    db: Session = Depends(get_db),
    admin: models.User = Depends(get_current_admin),
):
    items, total = crud.audit.list_events(
        db,
        limit=limit,
        offset=offset,
        network_id=network_id,
        action=action,
        object_type=object_type,
        username=username,
    )
    return schemas.AuditEventPage(
        items=items, total=total, limit=limit, offset=offset
    )
