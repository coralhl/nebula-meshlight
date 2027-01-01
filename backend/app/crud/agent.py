"""Agent API business logic: enrollment, heartbeat and desired state."""

import ipaddress
import re
from datetime import datetime, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models, schemas
from app.crud.audit import record_event
from app.crud.certs import (
    issue_peer_certificate,
    maybe_renew_peer_certificate,
)
from app.crud.rollouts import get_agent_update_info, reconcile_heartbeat
from app.crud.settings import get_settings
from app.crud.state import compile_desired_state
from app.crud.updates import get_instance_versions, latest_registered_agent_version
from app.errors import ApiError
from app.utils.tokens import generate_agent_token, hash_token

DEFAULT_POLL_SECONDS = 15


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _check_setup_key(
    db: Session, raw_key: str
) -> models.SetupKey:
    setup_key = (
        db.query(models.SetupKey)
        .filter(models.SetupKey.key_hash == hash_token(raw_key))
        .first()
    )
    if not setup_key or setup_key.revoked_at is not None:
        raise ApiError(
            401, "setup_key_invalid", "Invalid or expired setup key"
        )
    if _as_utc(setup_key.expires_at) <= _now():
        raise ApiError(
            401, "setup_key_invalid", "Invalid or expired setup key"
        )
    if not setup_key.reusable:
        if setup_key.uses >= 1:
            raise ApiError(
                401, "setup_key_invalid", "Invalid or expired setup key"
            )
    elif setup_key.max_uses is not None and setup_key.uses >= setup_key.max_uses:
        raise ApiError(
            401, "setup_key_invalid", "Invalid or expired setup key"
        )
    return setup_key


def _allocate_ip(network: models.Network, used_ips: set[str]) -> str:
    overlay = ipaddress.IPv4Network(network.cidr, strict=True)
    for host in overlay.hosts():
        candidate = str(host)
        if candidate not in used_ips:
            return candidate
    raise ApiError(
        409, "address_pool_exhausted", "No free overlay addresses left"
    )


def _generate_dns_name(db: Session, network_id: int, name: str) -> str:
    slug = re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-")
    slug = re.sub(r"-{2,}", "-", slug)
    if not slug:
        slug = "peer"
    slug = slug[:63].strip("-") or "peer"

    taken = {
        dns_name
        for (dns_name,) in db.query(models.Node.dns_name)
        .filter(
            models.Node.network_id == network_id,
            models.Node.dns_name.isnot(None),
        )
        .all()
    }
    taken.update(
        record_name
        for (record_name,) in db.query(models.DnsRecord.name)
        .filter(models.DnsRecord.network_id == network_id)
        .all()
    )

    candidate = slug
    counter = 2
    while candidate in taken:
        suffix = f"-{counter}"
        candidate = f"{slug[: 63 - len(suffix)].rstrip('-')}{suffix}"
        counter += 1
    return candidate


def enroll(
    db: Session, payload: schemas.EnrollRequest
) -> tuple[models.Node, str, schemas.AgentStateResponse]:
    """Enroll an agent, allocate an IP, sign a certificate and build state."""
    setup_key = _check_setup_key(db, payload.setup_key)
    network = db.get(models.Network, setup_key.network_id)
    if not network:
        raise ApiError(400, "network_not_found", "Network not found")

    existing_name = (
        db.query(models.Node)
        .filter(
            models.Node.network_id == network.id,
            models.Node.name == payload.name,
        )
        .first()
    )
    if existing_name:
        raise ApiError(
            409, "peer_name_conflict", "Peer with this name already exists"
        )

    used_ips = {
        ip
        for (ip,) in db.query(models.Node.ip)
        .filter(
            models.Node.network_id == network.id,
            models.Node.ip.isnot(None),
        )
        .all()
    }
    ip = _allocate_ip(network, used_ips)
    dns_name = _generate_dns_name(db, network.id, payload.name)
    raw_token = generate_agent_token()

    peer = models.Node(
        network_id=network.id,
        ca_id=network.ca_id,
        name=payload.name,
        ip=ip,
        dns_name=dns_name,
        public_key=payload.public_key,
        hostname=payload.hostname,
        os=payload.os,
        arch=payload.arch,
        os_version=payload.os_version,
        kernel_version=payload.kernel_version,
        agent_version=payload.agent_version,
        agent_token_hash=hash_token(raw_token),
        status="active",
        is_lighthouse=False,
        is_relay=False,
    )
    if setup_key.default_group_id is not None:
        group = db.get(models.Group, setup_key.default_group_id)
        if group and group.network_id == network.id:
            peer.groups = [group]

    db.add(peer)
    try:
        db.flush()
        issue_peer_certificate(db, network, peer)
        network.state_version += 1
        setup_key.uses += 1
        db.commit()
    except ApiError:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(
            409, "enroll_conflict", "Peer conflicts with existing data"
        ) from exc

    db.refresh(peer)
    db.refresh(network)
    state = compile_desired_state(db, network, peer)
    return peer, raw_token, state


def get_info(db: Session, peer: models.Node) -> schemas.AgentInfoResponse:
    network = db.get(models.Network, peer.network_id)
    if network is None:
        raise ApiError(400, "network_not_found", "Network not found")
    peers = (
        db.query(models.Node)
        .filter(
            models.Node.network_id == peer.network_id,
            models.Node.status != "revoked",
        )
        .all()
    )
    versions = get_instance_versions(
        peer.agent_version, latest_registered_agent_version(db)
    )
    return schemas.AgentInfoResponse(
        network=schemas.AgentNetworkInfo(
            id=network.id,
            name=network.name,
            cidr=network.cidr,
            online=sum(1 for item in peers if item.online),
            total=len(peers),
        ),
        certificate=schemas.AgentCertificateInfo(
            status=peer.status,
            presence=peer.presence,
            valid_until=peer.valid_until,
            cert_renew_at=peer.cert_renew_at,
            last_seen=peer.last_seen,
        ),
        versions=schemas.AgentVersionsInfo(**versions),
    )


def get_state(
    db: Session, peer: models.Node
) -> schemas.AgentStateResponse:
    network = db.get(models.Network, peer.network_id)
    if not network:
        raise ApiError(400, "network_not_found", "Network not found")
    maybe_renew_peer_certificate(db, network, peer)
    return compile_desired_state(db, network, peer)


def heartbeat(
    db: Session, peer: models.Node, payload: schemas.HeartbeatRequest
) -> schemas.HeartbeatResponse:
    peer.last_seen = _now()
    peer.applied_state_version = payload.applied_state_version
    peer.applied_state_hash = payload.applied_state_hash
    peer.agent_version = payload.agent_version
    peer.hostname = payload.hostname
    for field in ("os", "arch", "os_version", "kernel_version"):
        value = getattr(payload, field)
        if value is not None:
            setattr(peer, field, value)
    peer.agent_status = payload.status
    peer.last_error = payload.last_error
    if payload.checkin_interval_seconds is not None:
        peer.checkin_interval_seconds = payload.checkin_interval_seconds
    if payload.peer_reachability and peer.is_lighthouse:
        target_ids = []
        for key in payload.peer_reachability:
            try:
                target_ids.append(int(key))
            except ValueError:
                continue
        if target_ids:
            targets = (
                db.query(models.Node)
                .filter(
                    models.Node.network_id == peer.network_id,
                    models.Node.id.in_(target_ids),
                    models.Node.id != peer.id,
                    models.Node.status == "active",
                )
                .all()
            )
            checked_at = peer.last_seen
            for target in targets:
                target.lighthouse_reachable = bool(
                    payload.peer_reachability[str(target.id)]
                )
                target.lighthouse_checked_at = checked_at
    drift_started = False
    if payload.drift_detected is not None:
        was_drift = bool(peer.drift_detected)
        if payload.drift_detected:
            files = payload.drift_files or []
            peer.drift_detected = True
            peer.drift_files = files
            peer.last_drift_at = peer.last_seen
            drift_started = not was_drift
        else:
            peer.drift_detected = False
            peer.drift_files = None
    if payload.logs is not None:
        peer.agent_logs = [
            line[:500] for line in payload.logs[-80:]
        ]
    db.commit()
    db.refresh(peer)
    reconcile_heartbeat(
        db,
        peer,
        status=payload.status,
        last_error=payload.last_error,
        agent_version=payload.agent_version,
    )
    if drift_started:
        record_event(
            db,
            action="peer.drift_detected",
            object_type="peer",
            object_id=peer.id,
            network_id=peer.network_id,
            username="agent",
            details={"files": peer.drift_files},
        )

    network = db.get(models.Network, peer.network_id)
    if not network:
        raise ApiError(400, "network_not_found", "Network not found")
    maybe_renew_peer_certificate(db, network, peer)
    state = compile_desired_state(db, network, peer)
    settings = get_settings(db)
    poll_seconds = settings.agent_poll_interval_seconds
    if poll_seconds < 1 or poll_seconds > 3600:
        poll_seconds = DEFAULT_POLL_SECONDS
    agent_update = get_agent_update_info(db, peer, only_active=True)
    if agent_update is not None and agent_update.version == payload.agent_version:
        agent_update = None
    return schemas.HeartbeatResponse(
        state_version=network.state_version,
        state_hash=state.state_hash,
        has_update=payload.applied_state_hash != state.state_hash,
        next_poll_seconds=poll_seconds,
        agent_update=agent_update,
    )
