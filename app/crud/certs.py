"""Peer certificate issuance using nebula-cert."""

import ipaddress
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app import models
from app.crud.settings import get_settings
from app.errors import ApiError
from app.utils.certs import cert_fingerprint
from app.utils.crypto import SecretError, decrypt_secret
from app.utils.nebula import NebulaError, sign_host_public_key

PEER_CERT_VALID_DAYS = 365


def peer_cert_networks(network: models.Network, peer: models.Node) -> str:
    """Return the peer overlay network as ip/prefix from the network CIDR."""
    prefix = ipaddress.IPv4Network(network.cidr, strict=True).prefixlen
    return f"{peer.ip}/{prefix}"


def peer_unsafe_networks(db: Session, peer: models.Node) -> list[str]:
    """Collect unsafe networks from enabled routes and resources served by this peer."""
    routes = (
        db.query(models.Route)
        .filter(
            models.Route.network_id == peer.network_id,
            models.Route.via_peer_id == peer.id,
            models.Route.enabled.is_(True),
        )
        .order_by(models.Route.id)
        .all()
    )
    result: list[str] = []
    for route in routes:
        if route.kind == "exit":
            cidrs = ["0.0.0.0/1", "128.0.0.0/1"]
        elif route.cidr:
            cidrs = [route.cidr]
        else:
            cidrs = []
        for cidr in cidrs:
            if cidr not in result:
                result.append(cidr)

    resources = (
        db.query(models.Resource)
        .filter(
            models.Resource.network_id == peer.network_id,
            models.Resource.via_peer_id == peer.id,
            models.Resource.enabled.is_(True),
        )
        .order_by(models.Resource.id)
        .all()
    )
    for resource in resources:
        cidr = (
            f"{resource.value}/32"
            if resource.kind == "ip"
            else resource.value
        )
        if cidr not in result:
            result.append(cidr)
    return result


def issue_peer_certificate(
    db: Session,
    network: models.Network,
    peer: models.Node,
    *,
    duration_days: int | None = None,
) -> None:
    """Sign and store a peer certificate using its public key."""
    if peer.status == "revoked":
        raise ApiError(409, "peer_revoked", "Peer is revoked")
    if not peer.public_key:
        raise ApiError(
            400, "public_key_missing", "Peer has no public key"
        )
    if duration_days is None:
        duration_days = get_settings(db).peer_cert_valid_days
    if duration_days < 1:
        duration_days = PEER_CERT_VALID_DAYS

    ca = db.get(models.CA, network.ca_id)
    if not ca:
        raise ApiError(400, "ca_not_found", "CA not found")

    effective_days = duration_days
    if ca.valid_until is not None:
        now_naive = datetime.now(timezone.utc).replace(tzinfo=None)
        remaining_days = (ca.valid_until - now_naive).days
        if remaining_days < 1:
            raise ApiError(400, "ca_expired", "CA has expired")
        effective_days = min(effective_days, remaining_days)

    try:
        ca_key = decrypt_secret(ca.key_encrypted)
        result = sign_host_public_key(
            name=peer.name,
            networks=peer_cert_networks(network, peer),
            public_key=peer.public_key,
            duration_days=effective_days,
            ca_crt=ca.crt,
            ca_key=ca_key,
            groups=[group.name for group in peer.groups],
            unsafe_networks=peer_unsafe_networks(db, peer),
        )
        fingerprint = cert_fingerprint(result["crt"])
    except (NebulaError, SecretError, ValueError) as exc:
        raise ApiError(400, "certificate_error", str(exc)) from exc

    peer.cert = result["crt"]
    peer.cert_fingerprint = fingerprint
    peer.valid_until = datetime.now(timezone.utc).replace(
        tzinfo=None
    ) + timedelta(days=effective_days)
