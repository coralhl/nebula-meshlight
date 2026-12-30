"""Peer administration logic."""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models, schemas
from app.crud.certs import issue_peer_certificate
from app.crud.common import (
    bump_state_version,
    get_groups_in_network,
    get_network_or_404,
    get_scoped_or_404,
)
from app.errors import ApiError
from app.utils.tokens import generate_agent_token, hash_token


def get_peer(
    db: Session, network_id: int, peer_id: int
) -> models.Node:
    return get_scoped_or_404(
        db,
        models.Node,
        network_id,
        peer_id,
        code="peer_not_found",
        detail="Peer not found",
    )


def list_peers(
    db: Session,
    network_id: int,
    *,
    limit: int,
    offset: int,
    status: str | None = None,
    group_id: int | None = None,
    role: str | None = None,
    q: str | None = None,
    include_revoked: bool = False,
) -> tuple[list[models.Node], int]:
    get_network_or_404(db, network_id)
    query = db.query(models.Node).filter(models.Node.network_id == network_id)

    if status is not None:
        query = query.filter(models.Node.status == status)
    elif not include_revoked:
        query = query.filter(models.Node.status != "revoked")

    if group_id is not None:
        query = query.filter(
            models.Node.groups.any(models.Group.id == group_id)
        )

    if role == "lighthouse":
        query = query.filter(models.Node.is_lighthouse.is_(True))
    elif role == "relay":
        query = query.filter(models.Node.is_relay.is_(True))
    elif role == "exit_node":
        exit_peer_ids = select(models.Route.via_peer_id).where(
            models.Route.network_id == network_id,
            models.Route.kind == "exit",
            models.Route.enabled.is_(True),
        )
        query = query.filter(models.Node.id.in_(exit_peer_ids))
    elif role is not None:
        raise ApiError(
            422,
            "validation_error",
            "Validation failed",
            fields={"role": "Unknown role"},
        )

    if q:
        pattern = f"%{q}%"
        query = query.filter(
            models.Node.name.ilike(pattern)
            | models.Node.dns_name.ilike(pattern)
            | models.Node.hostname.ilike(pattern)
        )

    total = query.count()
    items = query.order_by(models.Node.id).offset(offset).limit(limit).all()
    return items, total


def _check_peer_name(
    db: Session, network_id: int, name: str, exclude_id: int
) -> None:
    query = db.query(models.Node).filter(
        models.Node.network_id == network_id,
        models.Node.name == name,
        models.Node.id != exclude_id,
    )
    if query.first():
        raise ApiError(
            409, "peer_name_conflict", "Peer with this name already exists"
        )


def _check_peer_dns_name(
    db: Session, network_id: int, dns_name: str, exclude_id: int
) -> None:
    peer = (
        db.query(models.Node)
        .filter(
            models.Node.network_id == network_id,
            models.Node.dns_name == dns_name,
            models.Node.id != exclude_id,
        )
        .first()
    )
    if peer:
        raise ApiError(
            409, "dns_name_conflict", "DNS name already exists in the network"
        )
    record = (
        db.query(models.DnsRecord)
        .filter(
            models.DnsRecord.network_id == network_id,
            models.DnsRecord.name == dns_name,
        )
        .first()
    )
    if record:
        raise ApiError(
            409, "dns_name_conflict", "DNS name already exists in the network"
        )


def update_peer(
    db: Session,
    network_id: int,
    peer_id: int,
    payload: schemas.PeerUpdate,
) -> models.Node:
    peer = get_peer(db, network_id, peer_id)
    network = get_network_or_404(db, network_id)

    if "status" in payload.model_fields_set:
        raise ApiError(
            400, "immutable_field", "Field 'status' cannot be changed"
        )
    if peer.status == "revoked":
        raise ApiError(409, "peer_revoked", "Peer is revoked")

    changes = payload.model_dump(exclude_unset=True, exclude={"status"})

    if "name" in changes and changes["name"] != peer.name:
        _check_peer_name(db, network_id, changes["name"], peer_id)

    if "dns_name" in changes and changes["dns_name"] != peer.dns_name:
        _check_peer_dns_name(db, network_id, changes["dns_name"], peer_id)

    groups = None
    if "group_ids" in changes:
        groups = get_groups_in_network(
            db, network_id, changes["group_ids"]
        )

    final_is_lighthouse = changes.get(
        "is_lighthouse", peer.is_lighthouse
    )
    final_endpoint = changes.get(
        "lighthouse_endpoint", peer.lighthouse_endpoint
    )
    if final_is_lighthouse and not final_endpoint:
        raise ApiError(
            400,
            "lighthouse_endpoint_required",
            "Lighthouse requires lighthouse_endpoint",
        )

    for field in (
        "name",
        "dns_name",
        "is_lighthouse",
        "is_relay",
        "lighthouse_endpoint",
    ):
        if field in changes:
            setattr(peer, field, changes[field])
    if groups is not None:
        peer.groups = groups

    bump_state_version(network)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(
            409, "peer_conflict", "Peer conflicts with existing data"
        ) from exc
    db.refresh(peer)
    return peer


def disable_peer(
    db: Session, network_id: int, peer_id: int
) -> models.Node:
    peer = get_peer(db, network_id, peer_id)
    network = get_network_or_404(db, network_id)
    if peer.status == "revoked":
        raise ApiError(409, "peer_revoked", "Peer is revoked")
    if peer.status != "disabled":
        peer.status = "disabled"
        bump_state_version(network)
        db.commit()
        db.refresh(peer)
    return peer


def enable_peer(
    db: Session, network_id: int, peer_id: int
) -> models.Node:
    peer = get_peer(db, network_id, peer_id)
    network = get_network_or_404(db, network_id)
    if peer.status == "revoked":
        raise ApiError(409, "peer_revoked", "Peer is revoked")
    if peer.status == "active":
        return peer
    if peer.status != "disabled":
        raise ApiError(
            409, "peer_not_disabled", "Peer is not disabled"
        )
    peer.status = "active"
    bump_state_version(network)
    db.commit()
    db.refresh(peer)
    return peer


def revoke_peer(db: Session, network_id: int, peer_id: int) -> None:
    peer = get_peer(db, network_id, peer_id)
    network = get_network_or_404(db, network_id)
    if peer.status == "revoked":
        return
    peer.status = "revoked"
    db.query(models.DnsRecord).filter(
        models.DnsRecord.peer_id == peer_id,
        models.DnsRecord.network_id == network_id,
    ).delete(synchronize_session=False)
    bump_state_version(network)
    db.commit()


def purge_peer(
    db: Session, network_id: int, peer_id: int
) -> None:
    """Permanently remove a revoked peer while retaining its cert blocklist."""
    peer = get_peer(db, network_id, peer_id)
    network = get_network_or_404(db, network_id)
    if peer.status != "revoked":
        raise ApiError(
            409,
            "peer_not_revoked",
            "Only revoked peers can be deleted permanently",
        )
    if (
        db.query(models.Resource.id)
        .filter(models.Resource.via_peer_id == peer_id)
        .first()
    ):
        raise ApiError(
            409,
            "peer_in_use",
            "Peer is used as a routing peer for resources",
        )
    if (
        db.query(models.Route.id)
        .filter(models.Route.via_peer_id == peer_id)
        .first()
    ):
        raise ApiError(
            409,
            "peer_in_use",
            "Peer is used as a gateway for routes",
        )
    if peer.cert_fingerprint:
        exists = (
            db.query(models.PeerCertBlocklist.id)
            .filter(
                models.PeerCertBlocklist.network_id == network_id,
                models.PeerCertBlocklist.fingerprint == peer.cert_fingerprint,
            )
            .first()
        )
        if not exists:
            db.add(
                models.PeerCertBlocklist(
                    network_id=network_id,
                    fingerprint=peer.cert_fingerprint,
                )
            )
    db.query(models.DnsRecord).filter(
        models.DnsRecord.peer_id == peer_id,
        models.DnsRecord.network_id == network_id,
    ).delete(synchronize_session=False)
    db.query(models.NodeGroup).filter(
        models.NodeGroup.node_id == peer_id
    ).delete(synchronize_session=False)
    db.delete(peer)
    bump_state_version(network)
    db.commit()


def rotate_peer_token(
    db: Session, network_id: int, peer_id: int
) -> str:
    peer = get_peer(db, network_id, peer_id)
    if peer.status == "revoked":
        raise ApiError(409, "peer_revoked", "Peer is revoked")
    raw_token = generate_agent_token()
    peer.agent_token_hash = hash_token(raw_token)
    db.commit()
    return raw_token


def reissue_peer_certificate(
    db: Session, network_id: int, peer_id: int
) -> models.Node:
    peer = get_peer(db, network_id, peer_id)
    network = get_network_or_404(db, network_id)
    issue_peer_certificate(db, network, peer)
    bump_state_version(network)
    db.commit()
    db.refresh(peer)
    return peer
