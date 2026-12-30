"""Tests for automatic peer certificate renewal."""

import base64
import hashlib
import random
from datetime import datetime, timedelta, timezone

from app import models
from app.crud.certs import (
    RENEW_RETRY_DELAY,
    compute_cert_renew_at,
    maybe_renew_peer_certificate,
)
from app.utils.crypto import encrypt_secret
from app.utils.nebula import NebulaError
from app.utils.tokens import hash_token

OLD_CRT = "old-cert"
OLD_FP = hashlib.sha256(OLD_CRT.encode()).hexdigest()
NEW_CRT = (
    "-----BEGIN NEBULA CERTIFICATE-----\n"
    + base64.b64encode(b"renewed-peer").decode()
    + "\n-----END NEBULA CERTIFICATE-----\n"
)
NEW_FP = hashlib.sha256(b"renewed-peer").hexdigest()
AGENT_TOKEN = "nbat_renew_test"


def _setup(session_factory, *, renew_at, status="active", cert=OLD_CRT):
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
            name="office",
            cidr="10.50.0.0/16",
            ca_id=ca.id,
            dns_domain="office.nebula",
        )
        session.add(network)
        session.flush()
        peer = models.Node(
            name="laptop",
            ip="10.50.0.2",
            dns_name="laptop",
            network_id=network.id,
            status=status,
            public_key="peer-public-key",
            cert=cert,
            cert_fingerprint=OLD_FP,
            cert_renew_at=renew_at,
            valid_until=datetime.now(timezone.utc).replace(tzinfo=None)
            + timedelta(days=30),
            agent_token_hash=hash_token(AGENT_TOKEN),
        )
        session.add(peer)
        session.commit()
        return network.id, peer.id


def _agent_headers():
    return {"Authorization": f"Bearer {AGENT_TOKEN}"}


def test_compute_cert_renew_at_jitter_bounds():
    issued = datetime(2026, 1, 1, tzinfo=timezone.utc)
    low = compute_cert_renew_at(issued, 300, rng=random.Random(0))
    assert issued + timedelta(days=300 * 0.5) <= low
    assert low <= issued + timedelta(days=300 * 0.9)
    # Average around 2/3 of lifetime.
    values = [
        compute_cert_renew_at(issued, 300, rng=random.Random(seed))
        for seed in range(50)
    ]
    avg_days = sum((v - issued).total_seconds() for v in values) / len(values) / 86400
    assert 190 < avg_days < 210


def test_state_fetch_renews_due_certificate(
    client, session_factory, monkeypatch
):
    past = datetime.now(timezone.utc) - timedelta(minutes=1)
    network_id, peer_id = _setup(session_factory, renew_at=past)
    calls = []

    def fake_sign(**kwargs):
        calls.append(kwargs)
        return {"crt": NEW_CRT}

    monkeypatch.setattr("app.crud.certs.sign_host_public_key", fake_sign)
    resp = client.get("/api/agent/v1/state", headers=_agent_headers())
    assert resp.status_code == 200, resp.text
    assert resp.json()["cert"] == NEW_CRT
    assert len(calls) == 1
    with session_factory() as session:
        peer = session.get(models.Node, peer_id)
        network = session.get(models.Network, network_id)
        assert peer.cert == NEW_CRT
        assert peer.cert_fingerprint == NEW_FP
        assert peer.cert_renew_at is not None
        assert peer.cert_renew_at.replace(tzinfo=timezone.utc) > datetime.now(
            timezone.utc
        )
        assert network.state_version == 2
    # Second fetch with the fresh ETag does not renew again.
    resp2 = client.get(
        "/api/agent/v1/state",
        headers={
            **_agent_headers(),
            "If-None-Match": resp.headers["ETag"],
        },
    )
    assert resp2.status_code == 304
    assert len(calls) == 1


def test_state_fetch_skips_renewal_before_due(
    client, session_factory, monkeypatch
):
    future = datetime.now(timezone.utc) + timedelta(days=100)
    _network_id, peer_id = _setup(session_factory, renew_at=future)

    def fail(**_kwargs):
        raise AssertionError("should not renew before due")

    monkeypatch.setattr("app.crud.certs.sign_host_public_key", fail)
    resp = client.get("/api/agent/v1/state", headers=_agent_headers())
    assert resp.status_code == 200
    with session_factory() as session:
        assert session.get(models.Node, peer_id).cert == OLD_CRT


def test_heartbeat_renews_and_returns_has_update(
    client, session_factory, monkeypatch
):
    past = datetime.now(timezone.utc) - timedelta(minutes=1)
    _network_id, peer_id = _setup(session_factory, renew_at=past)
    monkeypatch.setattr(
        "app.crud.certs.sign_host_public_key", lambda **_: {"crt": NEW_CRT}
    )
    resp = client.post(
        "/api/agent/v1/heartbeat",
        json={
            "applied_state_version": 1,
            "applied_state_hash": "sha256:" + "0" * 64,
            "agent_version": "0.3.0",
            "hostname": "laptop",
            "status": "ok",
        },
        headers=_agent_headers(),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["has_update"] is True
    with session_factory() as session:
        assert session.get(models.Node, peer_id).cert == NEW_CRT


def test_renewal_failure_backs_off_without_breaking_state(
    client, session_factory, monkeypatch
):
    past = datetime.now(timezone.utc) - timedelta(minutes=1)
    _network_id, peer_id = _setup(session_factory, renew_at=past)

    def fail(**_kwargs):
        raise NebulaError("nebula-cert failed")

    monkeypatch.setattr("app.crud.certs.sign_host_public_key", fail)
    resp = client.get("/api/agent/v1/state", headers=_agent_headers())
    assert resp.status_code == 200, resp.text
    assert resp.json()["cert"] == OLD_CRT
    with session_factory() as session:
        peer = session.get(models.Node, peer_id)
        assert peer.cert == OLD_CRT
        assert peer.cert_renew_at is not None
        renew_at = peer.cert_renew_at
        if renew_at.tzinfo is None:
            renew_at = renew_at.replace(tzinfo=timezone.utc)
        assert renew_at > datetime.now(timezone.utc) + RENEW_RETRY_DELAY - timedelta(
            minutes=1
        )


def test_non_active_peer_is_not_renewed(client, session_factory, monkeypatch):
    past = datetime.now(timezone.utc) - timedelta(minutes=1)
    _network_id, peer_id = _setup(
        session_factory, renew_at=past, status="disabled"
    )
    with session_factory() as session:
        peer = session.get(models.Node, peer_id)
        network = session.query(models.Network).first()
        monkeypatch.setattr(
            "app.crud.certs.sign_host_public_key",
            lambda **_: (_ for _ in ()).throw(AssertionError("no renewal")),
        )
        assert maybe_renew_peer_certificate(session, network, peer) is False
        assert session.get(models.Node, peer_id).cert == OLD_CRT
