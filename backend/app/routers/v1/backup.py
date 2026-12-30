"""Encrypted instance backup export/import endpoints."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.crud.backup import MAX_ARCHIVE_BYTES
from app.database import get_db
from app.deps import get_current_admin, require_admin_step_up

router = APIRouter()


@router.get("/status", response_model=schemas.BackupStatus)
def backup_status(
    db: Session = Depends(get_db),
    admin: models.User = Depends(get_current_admin),
):
    return crud.backup.backup_status(db, admin)


@router.post("/export")
def export_backup(
    payload: schemas.BackupPassphrase,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_admin_step_up),
):
    content = crud.backup.export_backup_archive(db, payload.passphrase)
    crud.audit.record_event(
        db,
        user=admin,
        action="backup.export",
        object_type="backup",
        details={"format_version": crud.backup.FORMAT_VERSION},
    )
    filename = (
        "nebula-meshlight-backup-"
        + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        + ".nmlbackup"
    )
    return Response(
        content=content,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/import", response_model=schemas.BackupImportResponse)
def import_backup(
    file: UploadFile = File(...),
    passphrase: str = Form(..., min_length=8, max_length=256),
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_admin_step_up),
):
    actor_username = admin.username
    blob = file.file.read(MAX_ARCHIVE_BYTES + 1)
    counts = crud.backup.import_backup_archive(db, admin, blob, passphrase)
    crud.audit.record_event(
        db,
        username=actor_username,
        action="backup.import",
        object_type="backup",
        details={"imported": counts},
    )
    return schemas.BackupImportResponse(imported=counts)
