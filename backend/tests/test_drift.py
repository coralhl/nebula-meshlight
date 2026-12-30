"""Tests for agent configuration drift reporting."""

import base64
import hashlib
from datetime import datetime, timezone

from app import models
from app.utils.crypto import encrypt_secret
from app.utils.tokens import hash_token

TOKEN = "nbat_drift_test"


def _setup(session_factory):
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
        peer = models.Node(
            name="laptop",
            ip="10.50.0.2",
            dns_name="laptop",
            network_id=network.id,
            status="active",
            public_key="pub",
            cert="cert",
            cert_fingerprint=hashlib.sha256(b"cert").hexdigest(),
            agent_token_hash=hash_token(TOKEN),
        )
        session.add(peer)
        session.commit()
        return network.id, peer.id


def _heartbeat(client, **extra):
    payload = {
        "applied_state_version": 1,
        "applied_state_hash": "sha256:" + "0" * 64,
        "agent_version": "0.4.0",
        "hostname": "laptop",
        "status": "ok",
    }
    payload.update(extra)
    return client.post(
        "/api/agent/v1/heartbeat",
        json=payload,
        headers={"Authorization": f"Bearer {TOKEN}"},
    )


def test_drift_reported_cleared_and_audited(client, session_factory):
    network_id, peer_id = _setup(session_factory)
    resp = _heartbeat(
        client,
        status="degraded",
        drift_detected=True,
        drift_files=["config.yml", "node.key"],
    )
    assert resp.status_code == 200, resp.text
    with session_factory() as session:
        peer = session.get(models.Node, peer_id)
        assert peer.drift_detected is True
        assert peer.drift_files == ["config.yml", "node.key"]
        assert peer.last_drift_at is not None
        events = (
            session.query(models.AuditEvent)
            .filter(models.AuditEvent.action == "peer.drift_detected")
            .all()
        )
        assert len(events) == 1
        assert events[0].network_id == network_id

    # Repeated heartbeat while still drifting does not duplicate audit.
    resp = _heartbeat(
        client,
        status="degraded",
        drift_detected=True,
        drift_files=["config.yml", "node.key"],
    )
    assert resp.status_code == 200
    with session_factory() as session:
        peer = session.get(models.Node, peer_id)
        events = (
            session.query(models.AuditEvent)
            .filter(models.AuditEvent.action == "peer.drift_detected")
            .all()
        )
        assert len(events) == 1
        drift_at_before_clear = peer.last_drift_at

    # Clearing drift keeps last_drift_at.
    resp = _heartbeat(client, drift_detected=False)
    assert resp.status_code == 200
    with session_factory() as session:
        peer = session.get(models.Node, peer_id)
        assert peer.drift_detected is False
        assert peer.drift_files is None
        assert peer.last_drift_at == drift_at_before_clear


def test_heartbeat_without_drift_fields_preserves_state(client, session_factory):
    _network_id, peer_id = _setup(session_factory)
    assert _heartbeat(client, drift_detected=True, drift_files=["ca.crt"]).status_code == 200
    resp = _heartbeat(client)
    assert resp.status_code == 200
    with session_factory() as session:
        peer = session.get(models.Node, peer_id)
        assert peer.drift_detected is True
        assert peer.drift_files == ["ca.crt"]


def test_drift_files_validation(client, session_factory):
    _setup(session_factory)
    bad = _heartbeat(
        client, drift_detected=True, drift_files=["../etc/passwd"]
    )
    assert bad.status_code == 422
    too_many = _heartbeat(
        client, drift_detected=True, drift_files=[f"f{i}.txt" for i in range(21)]
    )
    assert too_many.status_code == 422


def test_peer_out_exposes_drift(client, session_factory, user_headers):
    network_id, peer_id = _setup(session_factory)
    _heartbeat(client, drift_detected=True, drift_files=["config.yml"])
    resp = client.get(
        f"/api/v1/networks/{network_id}/peers/{peer_id}",
        headers=user_headers["admin"],
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["drift_detected"] is True
    assert body["drift_files"] == ["config.yml"]
    assert body["last_drift_at"] is not None
