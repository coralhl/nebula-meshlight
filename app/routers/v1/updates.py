"""Update check endpoints for the v1 API."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.database import get_db
from app.deps import get_current_admin

router = APIRouter()


@router.get("")
def updates(
    network_id: int | None = Query(default=None, ge=1),
    db: Session = Depends(get_db),
    admin: models.User = Depends(get_current_admin),
):
    return crud.updates.get_updates(db, network_id=network_id)
