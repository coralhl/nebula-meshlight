"""Tests for peer presence and lighthouse reachability."""

import hashlib
from datetime import datetime, timedelta, timezone

from app import models
from app.utils.crypto import encrypt_secret
from app.utils.presence import (
    DEFAULT_INTERVAL_SECONDS,
    is_online,
    normalize_interval,
    presence_state,
)
from app.utils.tokens import hash_token

NOW = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)


def test_presence_state_machine():
    recent = NOW - timedelta(seconds=5)
    assert presence_state(recent, 15, now=NOW) == "active"
    assert presence_state(NOW - timedelta(seconds=20), 15, now=NOW) == "idle"
    assert presence_state(NOW - timedelta(seconds=200), 15, now=NOW) == "offline"
    assert presence_state(NOW - timedelta(hours=25), 15, now=NOW) == "re-enroll"
    assert presence_state(None, 15, now=NOW) == "unknown"


def test_presence_fresh_lighthouse_ping_overrides_stale_heartbeat():
    stale = NOW - timedelta(seconds=300)
    assert presence_state(stale, 15, now=NOW) == "offline"
    assert (
        presence_state(
            stale,
            15,
            lighthouse_reachable=True,
            lighthouse_checked_at=NOW - timedelta(seconds=10),
            now=NOW,
        )
        == "active"
    )
    # Stale probe and unreachable probe do not mark peer active.
    assert (
        presence_state(
            stale,
            15,
            lighthouse_reachable=True,
            lighthouse_checked_at=NOW - timedelta(minutes=10),
            now=NOW,
        )
        == "offline"
    )
    assert (
        presence_state(
            stale,
            15,
            lighthouse_reachable=False,
            lighthouse_checked_at=NOW - timedelta(seconds=10),
            now=NOW,
        )
        == "offline"
    )
    assert is_online(
        stale,
        15,
        True,
        NOW - timedelta(seconds=10),
        now=NOW,
    )


def test_presence_uses_reported_interval_and_clamps():
    assert normalize_interval(None) == DEFAULT_INTERVAL_SECONDS
    assert normalize_interval(1) == 5
    assert normalize_interval(99999) == 3600
    last_seen = NOW - timedelta(seconds=30)
    assert presence_state(last_seen, 60, now=NOW) == "active"
    assert presence_state(last_seen, 15, now=NOW) == "idle"


def _setup_lighthouse_network(session_factory):
    with session_factory() as session:
        ca = models.CA(
            name="ca",
            crt="ca-crt",
            key_encrypted=encrypt_secret("ca-key"),
            fingerprint="fp",
        )
        session.add(ca)
        session.flush()
        network = models.Network(
            name="office", cidr="10.50.0.0/16", ca_id=ca.id
        )
        session.add(network)
        session.flush()
        lh = models.Node(
            name="lh",
            ip="10.50.0.1",
            dns_name="lh",
            network_id=network.id,
            status="active",
            is_lighthouse=True,
            lighthouse_endpoint="lh.example.com:4242",
            public_key="pub",
            cert="cert",
            cert_fingerprint=hashlib.sha256(b"cert").hexdigest(),
            agent_token_hash=hash_token("nbat_lh"),
        )
        peer = models.Node(
            name="laptop",
            ip="10.50.0.2",
            dns_name="laptop",
            network_id=network.id,
            status="active",
            public_key="pub",
            cert="cert",
            cert_fingerprint=hashlib.sha256(b"cert").hexdigest(),
            agent_token_hash=hash_token("nbat_peer"),
        )
        session.add_all([lh, peer])
        session.commit()
        return network.id, lh.id, peer.id


def _heartbeat(client, token, **extra):
    payload = {
        "applied_state_version": 1,
        "applied_state_hash": "sha256:" + "0" * 64,
        "agent_version": "0.4.0",
        "hostname": "host",
        "status": "ok",
    }
    payload.update(extra)
    return client.post(
        "/api/agent/v1/heartbeat",
        json=payload,
        headers={"Authorization": f"Bearer {token}"},
    )


def test_heartbeat_lighthouse_reachability_and_interval(
    client, session_factory
):
    _network_id, lh_id, peer_id = _setup_lighthouse_network(session_factory)
    resp = _heartbeat(
        client,
        "nbat_lh",
        checkin_interval_seconds=30,
        peer_reachability={str(peer_id): True},
    )
    assert resp.status_code == 200, resp.text
    with session_factory() as session:
        lh = session.get(models.Node, lh_id)
        peer = session.get(models.Node, peer_id)
        assert lh.checkin_interval_seconds == 30
        assert peer.lighthouse_reachable is True
        assert peer.lighthouse_checked_at is not None
        assert peer.presence == "active"

    # Non-lighthouse cannot report reachability.
    resp = _heartbeat(
        client,
        "nbat_peer",
        peer_reachability={str(lh_id): True},
    )
    assert resp.status_code == 200
    with session_factory() as session:
        lh = session.get(models.Node, lh_id)
        assert lh.lighthouse_reachable is None


def test_heartbeat_reachability_ignores_other_networks(client, session_factory):
    network_id, lh_id, peer_id = _setup_lighthouse_network(session_factory)
    with session_factory() as session:
        ca = models.CA(
            name="ca2",
            crt="ca-crt",
            key_encrypted=encrypt_secret("ca-key"),
            fingerprint="fp2",
        )
        session.add(ca)
        session.flush()
        other_net = models.Network(
            name="other", cidr="10.60.0.0/16", ca_id=ca.id
        )
        session.add(other_net)
        session.flush()
        foreign = models.Node(
            name="foreign",
            ip="10.60.0.2",
            dns_name="foreign",
            network_id=other_net.id,
            status="active",
            public_key="pub",
            cert="cert",
            cert_fingerprint=hashlib.sha256(b"cert").hexdigest(),
        )
        session.add(foreign)
        session.commit()
        foreign_id = foreign.id
        assert other_net.id != network_id

    assert (
        _heartbeat(
            client,
            "nbat_lh",
            peer_reachability={str(foreign_id): True, str(peer_id): False},
        ).status_code
        == 200
    )
    with session_factory() as session:
        peer = session.get(models.Node, peer_id)
        foreign = session.get(models.Node, foreign_id)
        assert peer.lighthouse_reachable is False
        assert foreign.lighthouse_reachable is None


def test_heartbeat_validation(client, session_factory):
    _setup_lighthouse_network(session_factory)
    assert _heartbeat(client, "nbat_lh", checkin_interval_seconds=0).status_code == 422
    assert (
        _heartbeat(
            client, "nbat_lh", peer_reachability={"not-an-id": True}
        ).status_code
        == 422
    )


def test_peer_out_exposes_presence(client, session_factory, user_headers):
    network_id, _lh_id, peer_id = _setup_lighthouse_network(session_factory)
    assert (
        _heartbeat(
            client,
            "nbat_peer",
            checkin_interval_seconds=20,
            peer_reachability={str(peer_id): True},
        ).status_code
        == 200
    )
    # peer is not a lighthouse: reachability from it is ignored, but presence/status exposed
    resp = client.get(
        f"/api/v1/networks/{network_id}/peers/{peer_id}",
        headers=user_headers["admin"],
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["checkin_interval_seconds"] == 20
    assert body["presence"] in {"active", "idle", "offline", "re-enroll", "unknown"}
    assert isinstance(body["online"], bool)
    assert "lighthouse_reachable" in body
    assert "lighthouse_checked_at" in body
