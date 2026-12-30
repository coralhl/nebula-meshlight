"""Network CRUD and status logic."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models, schemas
from app.errors import ApiError

ONLINE_THRESHOLD_SECONDS = 45


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _is_online(last_seen: datetime | None, now: datetime) -> bool:
    if last_seen is None:
        return False
    if last_seen.tzinfo is None:
        last_seen = last_seen.replace(tzinfo=timezone.utc)
    return last_seen >= now - timedelta(seconds=ONLINE_THRESHOLD_SECONDS)


def get_network_or_404(db: Session, network_id: int) -> models.Network:
    network = db.get(models.Network, network_id)
    if not network:
        raise ApiError(404, "network_not_found", "Network not found")
    return network


def list_networks(
    db: Session, *, limit: int, offset: int
) -> tuple[list[models.Network], int]:
    query = db.query(models.Network)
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
    online = sum(1 for peer in peers if _is_online(peer.last_seen, now))

    lighthouses = [
        schemas.LighthouseStatus(
            peer_id=peer.id,
            name=peer.name,
            online=_is_online(peer.last_seen, now),
            endpoint=peer.lighthouse_endpoint or "",
        )
        for peer in peers
        if peer.is_lighthouse
    ]
    relays = [
        schemas.RelayStatus(
            peer_id=peer.id,
            name=peer.name,
            online=_is_online(peer.last_seen, now),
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
        ),
        lighthouses=lighthouses,
        relays=relays,
        dns=schemas.DnsStatus(
            domain=network.dns_domain,
            servers=dns_servers,
        ),
    )
