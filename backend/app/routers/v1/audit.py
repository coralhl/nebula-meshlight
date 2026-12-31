"""Audit log endpoints for the v1 API."""

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.database import get_db
from app.deps import get_current_admin

router = APIRouter()


@router.get("/filters")
def get_audit_filters(
    db: Session = Depends(get_db),
    admin: models.User = Depends(get_current_admin),
):
    return crud.audit.list_filter_options(db)


@router.get("", response_model=schemas.AuditEventPage)
def list_audit_events(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    network_id: int | None = Query(default=None, ge=1),
    action: str | None = Query(default=None, max_length=64),
    object_type: str | None = Query(default=None, max_length=32),
    username: str | None = Query(default=None, max_length=64),
    q: str | None = Query(default=None, max_length=128),
    changes_only: bool = Query(default=False),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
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
        q=q,
        changes_only=changes_only,
        date_from=date_from,
        date_to=date_to,
    )
    return schemas.AuditEventPage(
        items=items, total=total, limit=limit, offset=offset
    )
