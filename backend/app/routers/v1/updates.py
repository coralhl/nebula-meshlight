"""Update check, signed release and rollout endpoints for the v1 API."""

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.database import get_db
from app.deps import get_current_admin, require_admin_step_up
from app.schemas import updates as update_schemas

router = APIRouter()


@router.get("")
def updates(
    network_id: int | None = Query(default=None, ge=1),
    db: Session = Depends(get_db),
    admin: models.User = Depends(get_current_admin),
):
    return crud.updates.get_updates(db, network_id=network_id)


@router.get("/releases", response_model=list[schemas.AgentReleaseOut])
def list_releases(
    db: Session = Depends(get_db),
    admin: models.User = Depends(get_current_admin),
):
    return [
        crud.rollouts.serialize_release(release)
        for release in crud.rollouts.list_releases(db)
    ]


@router.get("/github/releases", response_model=list[update_schemas.GithubReleaseOut])
def list_github_releases(
    db: Session = Depends(get_db),
    admin: models.User = Depends(get_current_admin),
):
    return crud.github_releases.list_github_releases(db)


@router.post("/github/releases/{tag}/download", response_model=schemas.AgentReleaseOut)
def download_github_release(
    tag: str,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_admin_step_up),
):
    release, created = crud.github_releases.download_github_release(db, tag, admin)
    if created:
        crud.audit.record_event(
            db,
            user=admin,
            action="agent_release.download",
            object_type="agent_release",
            object_id=release.id,
            details={"version": release.version, "tag": tag},
        )
    return crud.rollouts.serialize_release(release)


@router.post(
    "/releases",
    response_model=schemas.AgentReleaseOut,
    status_code=201,
)
def register_release(
    payload: schemas.ReleaseCreate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_admin_step_up),
):
    release, created = crud.rollouts.register_release(
        db, payload.manifest, payload.signature, admin
    )
    if created:
        crud.audit.record_event(
            db,
            user=admin,
            action="agent_release.register",
            object_type="agent_release",
            object_id=release.id,
            details={
                "version": release.version,
                "manifest_sha256": release.manifest_sha256,
            },
        )
    return crud.rollouts.serialize_release(release)


@router.delete("/releases/{release_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_release(
    release_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_admin_step_up),
):
    release = crud.rollouts.get_release_or_404(db, release_id)
    version = release.version
    crud.rollouts.purge_release(db, release)
    crud.audit.record_event(
        db,
        user=admin,
        action="agent_release.delete",
        object_type="agent_release",
        object_id=release_id,
        details={"version": version},
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/releases/scan", response_model=schemas.ReleaseScanResult)
def scan_releases(
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_admin_step_up),
):
    releases, errors = crud.rollouts.scan_releases(db, admin)
    crud.audit.record_event(
        db,
        user=admin,
        action="agent_release.scan",
        object_type="agent_release",
        details={"releases": len(releases), "errors": len(errors)},
    )
    return schemas.ReleaseScanResult(
        releases=[crud.rollouts.serialize_release(item) for item in releases],
        errors=errors,
    )


@router.get("/rollouts", response_model=list[schemas.AgentRolloutOut])
def list_rollouts(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    admin: models.User = Depends(get_current_admin),
):
    return [
        crud.rollouts.serialize_rollout(rollout)
        for rollout in crud.rollouts.list_rollouts(db, limit=limit)
    ]


@router.post("/rollouts/preview", response_model=update_schemas.RolloutPreviewOut)
def preview_rollout(
    payload: update_schemas.RolloutCreate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(get_current_admin),
):
    return crud.rollouts.preview_rollout(db, payload)


@router.post(
    "/rollouts",
    response_model=schemas.AgentRolloutOut,
    status_code=201,
)
def create_rollout(
    payload: schemas.RolloutCreate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_admin_step_up),
):
    rollout = crud.rollouts.create_rollout(db, payload, admin)
    crud.audit.record_event(
        db,
        user=admin,
        action="agent_rollout.start",
        object_type="agent_rollout",
        object_id=rollout.id,
        network_id=rollout.network_id,
        details={
            "release_version": rollout.release.version,
            "network_id": rollout.network_id,
            "group_id": rollout.group_id,
            "canary_percent": rollout.canary_percent,
            "targets": len(rollout.targets),
        },
    )
    return crud.rollouts.serialize_rollout(rollout)


@router.post("/rollouts/{rollout_id}/pause", response_model=schemas.AgentRolloutOut)
def pause_rollout(
    rollout_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_admin_step_up),
):
    rollout = crud.rollouts.pause_rollout(db, rollout_id)
    crud.audit.record_event(
        db,
        user=admin,
        action="agent_rollout.pause",
        object_type="agent_rollout",
        object_id=rollout.id,
        network_id=rollout.network_id,
        details={"release_version": rollout.release.version},
    )
    return crud.rollouts.serialize_rollout(rollout)


@router.post("/rollouts/{rollout_id}/resume", response_model=schemas.AgentRolloutOut)
def resume_rollout(
    rollout_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_admin_step_up),
):
    rollout = crud.rollouts.resume_rollout(db, rollout_id)
    crud.audit.record_event(
        db,
        user=admin,
        action="agent_rollout.resume",
        object_type="agent_rollout",
        object_id=rollout.id,
        network_id=rollout.network_id,
        details={"release_version": rollout.release.version},
    )
    return crud.rollouts.serialize_rollout(rollout)


@router.post("/rollouts/{rollout_id}/rollback", response_model=schemas.AgentRolloutOut)
def rollback_rollout(
    rollout_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_admin_step_up),
):
    old = crud.rollouts.get_rollout_or_404(db, rollout_id)
    old_release_version = old.release.version if old.release else None
    rollout = crud.rollouts.rollback_rollout(db, rollout_id, admin)
    crud.audit.record_event(
        db,
        user=admin,
        action="agent_rollout.rollback",
        object_type="agent_rollout",
        object_id=rollout_id,
        network_id=rollout.network_id,
        details={
            "from_version": old_release_version,
            "to_version": rollout.release.version,
            "new_rollout_id": rollout.id,
        },
    )
    return crud.rollouts.serialize_rollout(rollout)
