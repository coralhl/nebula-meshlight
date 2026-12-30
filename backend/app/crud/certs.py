"""Peer certificate issuance using nebula-cert."""

import ipaddress
import logging
import random
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app import models
from app.crud.audit import record_event
from app.crud.common import bump_state_version
from app.crud.settings import get_settings
from app.errors import ApiError
from app.utils.certs import cert_fingerprint
from app.utils.crypto import SecretError, decrypt_secret
from app.utils.nebula import NebulaError, sign_host_public_key

logger = logging.getLogger(__name__)

PEER_CERT_VALID_DAYS = 365
CERT_RENEW_FRACTION = 2.0 / 3.0
CERT_RENEW_JITTER = 0.15  # +-7.5% of lifetime
CERT_RENEW_MIN_FRACTION = 0.5
CERT_RENEW_MAX_FRACTION = 0.9
RENEW_RETRY_DELAY = timedelta(minutes=10)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def compute_cert_renew_at(
    issued_at: datetime, duration_days: int, *, rng: random.Random | None = None
) -> datetime:
    """Schedule renewal at ~2/3 of the lifetime with +-7.5% jitter."""
    if issued_at.tzinfo is None:
        issued_at = issued_at.replace(tzinfo=timezone.utc)
    jitter = (rng.random() if rng is not None else random.random()) - 0.5
    fraction = CERT_RENEW_FRACTION + jitter * CERT_RENEW_JITTER
    fraction = max(CERT_RENEW_MIN_FRACTION, min(CERT_RENEW_MAX_FRACTION, fraction))
    return issued_at + timedelta(days=duration_days * fraction)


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

    issued_at = datetime.now(timezone.utc)
    peer.cert = result["crt"]
    peer.cert_fingerprint = fingerprint
    peer.valid_until = issued_at.replace(tzinfo=None) + timedelta(
        days=effective_days
    )
    peer.cert_renew_at = compute_cert_renew_at(issued_at, effective_days)


def maybe_renew_peer_certificate(
    db: Session,
    network: models.Network,
    peer: models.Node,
    *,
    now: datetime | None = None,
) -> bool:
    """Renew an active peer's certificate when its renewal time has come.

    Called from agent state fetch and heartbeat. Failures are non-fatal for
    the caller and back off for RENEW_RETRY_DELAY to avoid spamming the CA.
    """
    now = _as_utc(now) if now is not None else datetime.now(timezone.utc)
    if peer.id is not None:
        locked = (
            db.query(models.Node)
            .filter(models.Node.id == peer.id)
            .with_for_update()
            .first()
        )
        if locked is not None:
            peer = locked
    if (
        peer.status != "active"
        or not peer.public_key
        or not peer.cert
        or peer.cert_renew_at is None
    ):
        return False
    if _as_utc(peer.cert_renew_at) > now:
        return False
    try:
        issue_peer_certificate(db, network, peer)
    except ApiError as exc:
        logger.warning(
            "automatic certificate renewal failed for peer %s: %s",
            peer.id,
            exc.detail,
        )
        peer.cert_renew_at = now + RENEW_RETRY_DELAY
        db.commit()
        return False
    bump_state_version(network)
    db.commit()
    db.refresh(peer)
    record_event(
        db,
        action="peer.cert_auto_renew",
        object_type="peer",
        object_id=peer.id,
        network_id=network.id,
        details={
            "valid_until": (
                peer.valid_until.isoformat() if peer.valid_until else None
            ),
            "next_renew_at": (
                peer.cert_renew_at.isoformat() if peer.cert_renew_at else None
            ),
        },
    )
    return True
