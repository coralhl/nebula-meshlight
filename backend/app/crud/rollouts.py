"""Signed agent releases and staged rollout logic."""

import hashlib
import math
import shutil
from datetime import datetime, timezone

from sqlalchemy import or_
from sqlalchemy.orm import Query, Session, joinedload

from app import models, schemas
from app.crud.audit import record_event
from app.errors import ApiError
from app.schemas import updates as update_schemas
from app.utils import release_manifest


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def serialize_release(release: models.AgentRelease) -> schemas.AgentReleaseOut:
    try:
        manifest = release_manifest.parse_manifest(release.manifest)
    except release_manifest.ManifestError:
        manifest = {"published_at": None, "artifacts": []}
    return schemas.AgentReleaseOut(
        id=release.id,
        version=release.version,
        manifest_sha256=release.manifest_sha256,
        published_at=manifest.get("published_at"),
        created_at=release.created_at,
        created_by=release.created_by.username if release.created_by else None,
        artifacts=[schemas.ReleaseArtifactOut(**item) for item in manifest["artifacts"]],
    )


def list_releases(db: Session) -> list[models.AgentRelease]:
    return (
        db.query(models.AgentRelease)
        .filter(models.AgentRelease.purged_at.is_(None))
        .order_by(models.AgentRelease.created_at.desc(), models.AgentRelease.id.desc())
        .all()
    )


def get_release_or_404(db: Session, release_id: int) -> models.AgentRelease:
    release = db.get(models.AgentRelease, release_id)
    if not release or release.purged_at is not None:
        raise ApiError(404, "release_not_found", "Release not found")
    return release


def purge_release(db: Session, release: models.AgentRelease) -> None:
    if release.purged_at is not None:
        raise ApiError(404, "release_not_found", "Release not found")
    active = (
        db.query(models.AgentRollout)
        .filter(
            models.AgentRollout.status.in_(("active", "paused")),
            or_(
                models.AgentRollout.release_id == release.id,
                models.AgentRollout.previous_release_id == release.id,
            ),
        )
        .first()
    )
    if active is not None:
        raise ApiError(
            409,
            "release_in_use",
            "Release is used by an active or paused rollout",
        )
    root = release_manifest.releases_dir().resolve()
    path = (root / release.version).resolve()
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise ApiError(400, "release_invalid", "Invalid release directory") from exc
    if path.exists():
        try:
            shutil.rmtree(path)
        except OSError as exc:
            raise ApiError(
                500,
                "release_delete_failed",
                f"Failed to remove release files: {exc}",
            ) from exc
    release.purged_at = _now()
    db.commit()
    db.refresh(release)


def register_release(
    db: Session,
    manifest_raw: str,
    signature: str,
    user: models.User,
) -> tuple[models.AgentRelease, bool]:
    try:
        manifest = release_manifest.validate_release(manifest_raw, signature)
    except release_manifest.ManifestError as exc:
        raise ApiError(400, "release_invalid", str(exc)) from exc
    version = manifest["version"]
    digest = release_manifest.manifest_sha256(manifest_raw)
    existing = (
        db.query(models.AgentRelease)
        .filter(models.AgentRelease.version == version)
        .first()
    )
    if existing:
        if existing.manifest_sha256 == digest and existing.signature == signature:
            if existing.purged_at is not None:
                existing.purged_at = None
                db.commit()
                db.refresh(existing)
            return existing, False
        raise ApiError(
            409,
            "release_exists",
            f"Release {version} is already registered with different content",
        )
    release = models.AgentRelease(
        version=version,
        manifest=manifest_raw,
        signature=signature,
        manifest_sha256=digest,
        created_by_id=user.id,
    )
    db.add(release)
    db.commit()
    db.refresh(release)
    return release, True


def scan_releases(db: Session, user: models.User) -> tuple[list[models.AgentRelease], list[str]]:
    entries, errors = release_manifest.scan_release_directory()
    for raw, signature, _version in entries:
        try:
            register_release(db, raw, signature, user)
        except ApiError as exc:
            errors.append(f"{_version}: {exc.detail}")
    return list_releases(db), errors


def _resolve_previous_release(
    db: Session, release: models.AgentRelease
) -> models.AgentRelease | None:
    return (
        db.query(models.AgentRelease)
        .filter(models.AgentRelease.purged_at.is_(None))
        .filter(models.AgentRelease.id != release.id)
        .order_by(models.AgentRelease.created_at.desc(), models.AgentRelease.id.desc())
        .first()
    )


def _get_active_rollout(db: Session) -> models.AgentRollout | None:
    return (
        db.query(models.AgentRollout)
        .filter(models.AgentRollout.status.in_(("active", "paused")))
        .first()
    )


def _resolve_scope(
    db: Session,
    network_id: int | None,
    group_id: int | None,
) -> tuple[int | None, models.Network | None, models.Group | None]:
    network = None
    if network_id is not None:
        network = db.get(models.Network, network_id)
        if not network:
            raise ApiError(404, "network_not_found", "Network not found")
    group = None
    if group_id is not None:
        group = db.get(models.Group, group_id)
        if not group:
            raise ApiError(404, "group_not_found", "Group not found")
        if network_id is None:
            network_id = group.network_id
            network = group.network
        elif group.network_id != network_id:
            raise ApiError(400, "group_network_mismatch", "Group belongs to another network")
    return network_id, network, group


def _resolve_rollout_previous_release(
    db: Session,
    release: models.AgentRelease,
    previous_release_id: int | None,
) -> models.AgentRelease | None:
    if previous_release_id is not None:
        if previous_release_id == release.id:
            raise ApiError(400, "invalid_previous_release", "Previous release must differ from target release")
        return get_release_or_404(db, previous_release_id)
    return _resolve_previous_release(db, release)


def _canary_count(candidate_count: int, canary_percent: int) -> int:
    if candidate_count <= 0:
        return 0
    return max(1, math.ceil(candidate_count * canary_percent / 100))


def _active_peers_query(
    db: Session, network_id: int | None, group_id: int | None
) -> Query:
    query = (
        db.query(models.Node)
        .options(joinedload(models.Node.network))
        .filter(models.Node.status == "active")
    )
    if network_id is not None:
        query = query.filter(models.Node.network_id == network_id)
    if group_id is not None:
        query = (
            query.join(
                models.NodeGroup,
                models.NodeGroup.node_id == models.Node.id,
            )
            .filter(models.NodeGroup.group_id == group_id)
        )
    return query


def _eligible_peers(
    db: Session,
    network_id: int | None,
    group_id: int | None,
    manifest: dict,
) -> list[models.Node]:
    peers = _active_peers_query(db, network_id, group_id).order_by(models.Node.id).all()
    return [
        peer
        for peer in peers
        if release_manifest.artifact_for_platform(manifest, peer.os, peer.arch)
        is not None
    ]


def _select_targets(
    db: Session,
    rollout: models.AgentRollout,
    manifest: dict,
    canary_percent: int,
) -> list[models.AgentRolloutTarget]:
    eligible = _eligible_peers(db, rollout.network_id, rollout.group_id, manifest)
    if not eligible:
        raise ApiError(
            400,
            "rollout_no_targets",
            "No active peers with a supported OS/architecture in rollout scope",
        )
    count = _canary_count(len(eligible), canary_percent)
    ordered = sorted(
        eligible,
        key=lambda peer: hashlib.sha256(
            f"{rollout.id}:{peer.id}".encode("utf-8")
        ).hexdigest(),
    )
    selected = ordered[:count]
    targets: list[models.AgentRolloutTarget] = []
    for peer in selected:
        state = "updated" if peer.agent_version == rollout.release.version else "pending"
        target = models.AgentRolloutTarget(
            rollout_id=rollout.id,
            peer_id=peer.id,
            state=state,
        )
        db.add(target)
        targets.append(target)
    if all(target.state == "updated" for target in targets):
        rollout.status = "completed"
        rollout.completed_at = _now()
    return targets


def _create_rollout(
    db: Session,
    *,
    release: models.AgentRelease,
    user: models.User,
    network_id: int | None,
    group_id: int | None,
    canary_percent: int,
    previous_release_id: int | None = None,
) -> models.AgentRollout:
    existing = _get_active_rollout(db)
    if existing:
        raise ApiError(
            409,
            "rollout_in_progress",
            "Another rollout is active or paused; resume or roll it back first",
        )
    network_id, _network, _group = _resolve_scope(db, network_id, group_id)
    previous = _resolve_rollout_previous_release(db, release, previous_release_id)
    manifest = release_manifest.parse_manifest(release.manifest)
    rollout = models.AgentRollout(
        release_id=release.id,
        previous_release_id=previous.id if previous else None,
        network_id=network_id,
        group_id=group_id,
        canary_percent=canary_percent,
        status="active",
        created_by_id=user.id,
    )
    db.add(rollout)
    db.flush()
    rollout.release = release
    try:
        _select_targets(db, rollout, manifest, canary_percent)
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(rollout)
    return rollout


def create_rollout(
    db: Session,
    payload: schemas.RolloutCreate,
    user: models.User,
) -> models.AgentRollout:
    release = get_release_or_404(db, payload.release_id)
    return _create_rollout(
        db,
        release=release,
        user=user,
        network_id=payload.network_id,
        group_id=payload.group_id,
        canary_percent=payload.canary_percent,
        previous_release_id=payload.previous_release_id,
    )


def preview_rollout(
    db: Session,
    payload: schemas.RolloutCreate,
) -> update_schemas.RolloutPreviewOut:
    """Read-only rollout preview; performs no writes, commits or audit events.

    ``candidates`` lists every eligible peer (not just the canary subset, whose
    selection hashes ``rollout.id`` known only at creation), ordered by
    ``(network_id, peer_name, peer_id)``.
    """
    release = get_release_or_404(db, payload.release_id)
    network_id, network, group = _resolve_scope(db, payload.network_id, payload.group_id)
    group_id = group.id if group else None
    previous = _resolve_rollout_previous_release(db, release, payload.previous_release_id)
    manifest = release_manifest.parse_manifest(release.manifest)
    eligible = _eligible_peers(db, network_id, group_id, manifest)
    scoped_peers = _active_peers_query(db, network_id, group_id).all()
    unsupported_count = sum(
        1
        for peer in scoped_peers
        if release_manifest.artifact_for_platform(manifest, peer.os, peer.arch) is None
    )
    candidate_count = len(eligible)
    active_rollout = _get_active_rollout(db)
    ordered = sorted(
        eligible,
        key=lambda peer: (peer.network_id or 0, peer.name, peer.id),
    )
    return update_schemas.RolloutPreviewOut(
        release_id=release.id,
        release_version=release.version,
        network_id=network_id,
        network_name=network.name if network else None,
        group_id=group_id,
        group_name=group.name if group else None,
        canary_percent=payload.canary_percent,
        candidate_count=candidate_count,
        canary_count=_canary_count(candidate_count, payload.canary_percent),
        unsupported_count=unsupported_count,
        previous_release_id=previous.id if previous else None,
        previous_release_version=previous.version if previous else None,
        active_rollout_id=active_rollout.id if active_rollout else None,
        candidates=[
            update_schemas.RolloutPreviewCandidateOut(
                peer_id=peer.id,
                peer_name=peer.name,
                network_id=peer.network_id or 0,
                network_name=peer.network.name if peer.network else None,
                os=peer.os,
                arch=peer.arch,
                agent_version=peer.agent_version,
                already_on_release=peer.agent_version == release.version,
            )
            for peer in ordered
        ],
    )


def serialize_rollout(rollout: models.AgentRollout) -> schemas.AgentRolloutOut:
    states = [target.state for target in rollout.targets]
    progress = schemas.RolloutProgress(
        total=len(states),
        pending=states.count("pending"),
        updated=states.count("updated"),
        failed=states.count("failed"),
    )
    targets = [
        schemas.RolloutTargetOut(
            peer_id=target.peer_id,
            peer_name=target.peer.name if target.peer else None,
            network_id=target.peer.network_id if target.peer else 0,
            state=target.state,
            last_error=target.last_error,
        )
        for target in sorted(rollout.targets, key=lambda item: item.peer_id)
    ]
    return schemas.AgentRolloutOut(
        id=rollout.id,
        status=rollout.status,
        release_id=rollout.release_id,
        release_version=rollout.release.version if rollout.release else "",
        previous_release_id=rollout.previous_release_id,
        previous_release_version=(
            rollout.previous_release.version if rollout.previous_release else None
        ),
        network_id=rollout.network_id,
        network_name=rollout.network.name if rollout.network else None,
        group_id=rollout.group_id,
        group_name=rollout.group.name if rollout.group else None,
        canary_percent=rollout.canary_percent,
        pause_reason=rollout.pause_reason,
        created_at=rollout.created_at,
        updated_at=rollout.updated_at,
        paused_at=rollout.paused_at,
        completed_at=rollout.completed_at,
        progress=progress,
        targets=targets,
    )


def list_rollouts(db: Session, limit: int = 50) -> list[models.AgentRollout]:
    return (
        db.query(models.AgentRollout)
        .order_by(models.AgentRollout.id.desc())
        .limit(limit)
        .all()
    )


def get_rollout_or_404(db: Session, rollout_id: int) -> models.AgentRollout:
    rollout = db.get(models.AgentRollout, rollout_id)
    if not rollout:
        raise ApiError(404, "rollout_not_found", "Rollout not found")
    return rollout


def pause_rollout(db: Session, rollout_id: int, reason: str = "manual") -> models.AgentRollout:
    rollout = get_rollout_or_404(db, rollout_id)
    if rollout.status != "active":
        raise ApiError(409, "rollout_not_active", "Only an active rollout can be paused")
    rollout.status = "paused"
    rollout.pause_reason = reason
    rollout.paused_at = _now()
    db.commit()
    db.refresh(rollout)
    return rollout


def resume_rollout(db: Session, rollout_id: int) -> models.AgentRollout:
    rollout = get_rollout_or_404(db, rollout_id)
    if rollout.status != "paused":
        raise ApiError(409, "rollout_not_paused", "Only a paused rollout can be resumed")
    rollout.status = "active"
    rollout.pause_reason = None
    rollout.paused_at = None
    db.commit()
    db.refresh(rollout)
    return rollout


def rollback_rollout(
    db: Session, rollout_id: int, user: models.User
) -> models.AgentRollout:
    rollout = get_rollout_or_404(db, rollout_id)
    if rollout.status not in ("active", "paused"):
        raise ApiError(409, "rollout_not_rollbackable", "Rollout cannot be rolled back")
    previous = None
    if rollout.previous_release_id is not None:
        previous = db.get(models.AgentRelease, rollout.previous_release_id)
    if previous is None:
        previous = _resolve_previous_release(db, rollout.release)
    if previous is None:
        raise ApiError(409, "no_previous_release", "No previous release is available for rollback")
    current_release_id = rollout.release_id
    rollout.status = "rolled_back"
    rollout.pause_reason = None
    rollout.updated_at = _now()
    rollout.completed_at = _now()
    db.flush()
    new_rollout = _create_rollout(
        db,
        release=previous,
        user=user,
        network_id=rollout.network_id,
        group_id=rollout.group_id,
        canary_percent=100,
        previous_release_id=current_release_id,
    )
    return new_rollout


def get_agent_update_info(
    db: Session, peer: models.Node, *, only_active: bool = False
) -> schemas.AgentUpdateInfo | None:
    target = (
        db.query(models.AgentRolloutTarget)
        .join(models.AgentRollout)
        .filter(
            models.AgentRollout.status == "active",
            models.AgentRolloutTarget.peer_id == peer.id,
        )
        .first()
    )
    release = None
    if target is not None:
        release = target.rollout.release
    elif not only_active:
        release = (
            db.query(models.AgentRelease)
            .filter(models.AgentRelease.purged_at.is_(None))
            .order_by(models.AgentRelease.created_at.desc(), models.AgentRelease.id.desc())
            .first()
        )
    if release is None:
        return None
    try:
        manifest = release_manifest.parse_manifest(release.manifest)
    except release_manifest.ManifestError:
        return None
    info = release_manifest.build_update_info(
        release_id=release.id,
        version=release.version,
        manifest_raw=release.manifest,
        signature=release.signature,
        manifest=manifest,
        os_name=peer.os,
        arch=peer.arch,
    )
    if info is None:
        return None
    return schemas.AgentUpdateInfo(**info)


def reconcile_heartbeat(
    db: Session,
    peer: models.Node,
    *,
    status: str,
    last_error: str | None,
    agent_version: str,
) -> None:
    target = (
        db.query(models.AgentRolloutTarget)
        .join(models.AgentRollout)
        .filter(
            models.AgentRollout.status == "active",
            models.AgentRolloutTarget.peer_id == peer.id,
        )
        .first()
    )
    if target is None:
        return
    rollout = target.rollout
    release = rollout.release
    error_text = (last_error or status)[:1000]
    update_failed = error_text.startswith("agent update failed:")
    unproven_target = agent_version == release.version and target.state != "updated"
    if status in ("error", "degraded") and (update_failed or unproven_target):
        target.state = "failed"
        target.last_error = error_text
        rollout.status = "paused"
        rollout.pause_reason = f"auto-pause: peer {peer.name}: {error_text}"[:1000]
        rollout.paused_at = _now()
        db.commit()
        record_event(
            db,
            action="agent_rollout.auto_paused",
            object_type="agent_rollout",
            object_id=rollout.id,
            network_id=peer.network_id,
            username="agent",
            details={
                "peer": peer.name,
                "error": error_text,
                "release_version": release.version,
            },
        )
        return
    if status != "ok" or agent_version != release.version:
        return
    changed = False
    if target.state != "updated":
        target.state = "updated"
        target.last_error = None
        changed = True
    if all(item.state == "updated" for item in rollout.targets):
        if rollout.status != "completed":
            rollout.status = "completed"
            rollout.completed_at = _now()
            changed = True
    if not changed:
        return
    db.commit()
    if rollout.status == "completed":
        record_event(
            db,
            action="agent_rollout.completed",
            object_type="agent_rollout",
            object_id=rollout.id,
            network_id=rollout.network_id,
            username="agent",
            details={"release_version": release.version},
        )
