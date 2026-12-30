"""Network CRUD and status logic."""

from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models, schemas
from app.errors import ApiError
from app.utils.presence import presence_state


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _presence(peer: models.Node, now: datetime) -> str:
    return presence_state(
        peer.last_seen,
        peer.checkin_interval_seconds,
        peer.lighthouse_reachable,
        peer.lighthouse_checked_at,
        now=now,
    )


def _is_online(peer: models.Node, now: datetime) -> bool:
    return _presence(peer, now) == "active"


def get_network_or_404(db: Session, network_id: int) -> models.Network:
    network = db.get(models.Network, network_id)
    if not network:
        raise ApiError(404, "network_not_found", "Network not found")
    return network


def list_networks(
    db: Session,
    *,
    limit: int,
    offset: int,
    network_ids: set[int] | None = None,
) -> tuple[list[models.Network], int]:
    query = db.query(models.Network)
    if network_ids is not None:
        query = query.filter(models.Network.id.in_(network_ids))
    total = query.count()
    items = query.order_by(models.Network.id).offset(offset).limit(limit).all()
    return items, total


def create_network(db: Session, payload: schemas.NetworkCreate) -> models.Network:
    if not db.get(models.CA, payload.ca_id):
        raise ApiError(400, "ca_not_found", "CA not found")
    if db.query(models.Network).filter(models.Network.name == payload.name).first():
        raise ApiError(
            409, "network_name_conflict", "Network with this name already exists"
        )

    network = models.Network(
        name=payload.name,
        cidr=payload.cidr,
        ca_id=payload.ca_id,
        dns_domain=payload.dns_domain,
    )
    db.add(network)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(
            409, "network_name_conflict", "Network with this name already exists"
        ) from exc
    db.refresh(network)
    return network


def update_network(
    db: Session, network_id: int, payload: schemas.NetworkUpdate
) -> models.Network:
    network = get_network_or_404(db, network_id)

    for field in ("cidr", "ca_id"):
        if field in payload.model_fields_set:
            raise ApiError(
                400, "immutable_field", f"Field '{field}' cannot be changed"
            )

    changes = payload.model_dump(exclude_unset=True, exclude={"cidr", "ca_id"})
    if "dns_domain" in changes and changes["dns_domain"] != network.dns_domain:
        network.state_version += 1
    for field, value in changes.items():
        setattr(network, field, value)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(
            409, "network_name_conflict", "Network with this name already exists"
        ) from exc
    db.refresh(network)
    return network


def delete_network(db: Session, network_id: int) -> None:
    network = get_network_or_404(db, network_id)

    active_peers = (
        db.query(models.Node)
        .filter(
            models.Node.network_id == network_id,
            models.Node.status != "revoked",
        )
        .count()
    )
    if active_peers:
        raise ApiError(409, "network_not_empty", "Network has active peers")

    node_ids = select(models.Node.id).where(models.Node.network_id == network_id)
    route_ids = select(models.Route.id).where(models.Route.network_id == network_id)
    resource_ids = select(models.Resource.id).where(
        models.Resource.network_id == network_id
    )

    db.execute(
        delete(models.DnsRecord).where(models.DnsRecord.network_id == network_id)
    )
    db.execute(
        delete(models.RouteGroup).where(models.RouteGroup.route_id.in_(route_ids))
    )
    db.execute(delete(models.Route).where(models.Route.network_id == network_id))
    db.execute(
        delete(models.Policy).where(models.Policy.network_id == network_id)
    )
    db.execute(
        delete(models.ResourceGroupMember).where(
            models.ResourceGroupMember.resource_id.in_(resource_ids)
        )
    )
    db.execute(
        delete(models.Resource).where(models.Resource.network_id == network_id)
    )
    db.execute(
        delete(models.ResourceGroup).where(
            models.ResourceGroup.network_id == network_id
        )
    )
    db.execute(
        delete(models.SetupKey).where(models.SetupKey.network_id == network_id)
    )
    db.execute(
        delete(models.NodeGroup).where(models.NodeGroup.node_id.in_(node_ids))
    )
    db.execute(delete(models.Node).where(models.Node.network_id == network_id))
    db.execute(
        delete(models.PeerCertBlocklist).where(
            models.PeerCertBlocklist.network_id == network_id
        )
    )
    db.execute(delete(models.Group).where(models.Group.network_id == network_id))
    db.delete(network)
    db.commit()


def network_status(db: Session, network_id: int) -> schemas.NetworkStatus:
    network = get_network_or_404(db, network_id)
    now = _now_utc()

    peers = (
        db.query(models.Node)
        .filter(
            models.Node.network_id == network_id,
            models.Node.status != "revoked",
        )
        .all()
    )
    presences = {peer.id: _presence(peer, now) for peer in peers}
    online = sum(1 for state in presences.values() if state == "active")
    by_presence: dict[str, int] = {}
    for state in presences.values():
        by_presence[state] = by_presence.get(state, 0) + 1
    by_os: dict[str, int] = {}
    for peer in peers:
        key = peer.os or "unknown"
        by_os[key] = by_os.get(key, 0) + 1

    lighthouses = [
        schemas.LighthouseStatus(
            peer_id=peer.id,
            name=peer.name,
            online=presences[peer.id] == "active",
            presence=presences[peer.id],
            endpoint=peer.lighthouse_endpoint or "",
        )
        for peer in peers
        if peer.is_lighthouse
    ]
    relays = [
        schemas.RelayStatus(
            peer_id=peer.id,
            name=peer.name,
            online=presences[peer.id] == "active",
            presence=presences[peer.id],
        )
        for peer in peers
        if peer.is_relay
    ]
    dns_servers = sorted(
        peer.ip for peer in peers if peer.is_lighthouse and peer.ip
    )

    return schemas.NetworkStatus(
        network_id=network.id,
        state_version=network.state_version,
        peers=schemas.NetworkStatusPeerCounts(
            total=len(peers),
            online=online,
            offline=len(peers) - online,
            by_presence=by_presence,
            by_os=by_os,
        ),
        lighthouses=lighthouses,
        relays=relays,
        dns=schemas.DnsStatus(
            domain=network.dns_domain,
            servers=dns_servers,
        ),
    )
