"""Tests for binary version/update checks."""

from datetime import datetime, timedelta, timezone

from app import models
from app.crud.updates import is_newer, parse_version
from app.utils.tokens import hash_token


def test_version_helpers():
    assert parse_version("v1.12.0") == (1, 12, 0)
    assert parse_version("0.2.0") == (0, 2, 0)
    assert parse_version(None) is None
    assert is_newer("1.13.0", "1.12.0") is True
    assert is_newer("1.12.0", "1.12.0") is False
    assert is_newer("1.11.0", "1.12.0") is False


def test_updates_endpoint(client, user_headers, session_factory, monkeypatch):
    headers = user_headers["admin"]
    monkeypatch.setattr(
        "app.crud.updates.fetch_latest_nebula_release",
        lambda: ("99.0.0", None),
    )

    def fake_binary_info(path, version_args, name):
        installed = "1.12.0" if name in ("nebula", "nebula-cert") else "0.2.0"
        return {
            "name": name,
            "installed": installed,
            "sha256": "a" * 64,
            "size": 1024,
            "path": str(path),
        }

    monkeypatch.setattr("app.crud.updates._binary_info", fake_binary_info)
    with session_factory() as session:
        ca = models.CA(
            name="ca", crt="crt", key_encrypted="enc:v1:x", fingerprint="fp"
        )
        session.add(ca)
        session.flush()
        network = models.Network(
            name="office", cidr="10.50.0.0/16", ca_id=ca.id
        )
        session.add(network)
        session.flush()
        session.add_all(
            [
                models.Node(
                    name="old",
                    ip="10.50.0.2",
                    dns_name="old",
                    network_id=network.id,
                    status="active",
                    agent_version="0.1.0",
                ),
                models.Node(
                    name="new",
                    ip="10.50.0.3",
                    dns_name="new",
                    network_id=network.id,
                    status="active",
                    agent_version="99.0.0",
                ),
            ]
        )
        session.commit()
        network_id = network.id

    resp = client.get(f"/api/v1/updates?network_id={network_id}", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["nebula"]["latest"] == "99.0.0"
    assert body["nebula"]["update_available"] is True
    assert body["nebula_cert"]["latest"] == "99.0.0"
    assert body["nebula_agent"]["download_url"] == "/downloads/nebula-agent"
    assert body["github_error"] is None
    assert body["peers"]["total"] == 2
    assert body["peers"]["outdated"] == 1
    assert body["peers"]["up_to_date"] == 1
    statuses = {item["name"]: item["status"] for item in body["peers"]["items"]}
    assert statuses == {"old": "outdated", "new": "up_to_date"}

    forbidden = client.get("/api/v1/updates", headers=user_headers["user"])
    assert forbidden.status_code == 403


def test_agent_updates_endpoint(client, session_factory, monkeypatch):
    monkeypatch.setattr(
        "app.crud.updates.get_agent_binary_info",
        lambda: {
            "name": "nebula-agent",
            "installed": "0.3.0",
            "sha256": "b" * 64,
            "size": 2048,
            "path": "/tmp/nebula-agent",
        },
    )
    with session_factory() as session:
        ca = models.CA(
            name="ca", crt="crt", key_encrypted="enc:v1:x", fingerprint="fp"
        )
        session.add(ca)
        session.flush()
        network = models.Network(
            name="office", cidr="10.50.0.0/16", ca_id=ca.id
        )
        session.add(network)
        session.flush()
        session.add(
            models.Node(
                name="laptop",
                ip="10.50.0.2",
                dns_name="laptop",
                network_id=network.id,
                status="active",
                agent_token_hash=hash_token("nbat_updates_test"),
            )
        )
        session.commit()

    resp = client.get(
        "/api/agent/v1/updates",
        headers={"Authorization": "Bearer nbat_updates_test"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["version"]
    assert body["sha256"]
    assert body["size"] > 0
    assert body["download_url"] == "/downloads/nebula-agent"

    unauthorized = client.get("/api/agent/v1/updates")
    assert unauthorized.status_code == 401


def test_agent_info_endpoint_uses_agent_token(
    client, session_factory, monkeypatch
):
    monkeypatch.setattr(
        "app.crud.agent.get_instance_versions",
        lambda version, agent_latest=None: {
            "nebula_installed": "1.12.0",
            "nebula_latest": "1.13.0",
            "nebula_update_available": True,
            "agent_installed": version,
            "agent_latest": "0.9.0",
            "agent_update_available": True,
            "peer_status": "outdated",
        },
    )
    now = datetime.now(timezone.utc)
    with session_factory() as session:
        ca = models.CA(
            name="ca", crt="crt", key_encrypted="enc:v1:x", fingerprint="fp"
        )
        session.add(ca)
        session.flush()
        network = models.Network(
            name="office", cidr="10.50.0.0/16", ca_id=ca.id
        )
        session.add(network)
        session.flush()
        session.add(
            models.Node(
                name="hpha",
                ip="10.50.0.2",
                dns_name="hpha",
                network_id=network.id,
                status="active",
                valid_until=now + timedelta(days=30),
                cert_renew_at=now + timedelta(days=10),
                last_seen=now,
                agent_version="0.8.0",
                agent_token_hash=hash_token("nbat_info_test"),
            )
        )
        session.add(
            models.Node(
                name="other",
                ip="10.50.0.3",
                dns_name="other",
                network_id=network.id,
                status="active",
                last_seen=now,
            )
        )
        session.commit()
        network_id = network.id

    resp = client.get(
        "/api/agent/v1/info",
        headers={"Authorization": "Bearer nbat_info_test"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["network"] == {
        "id": network_id,
        "name": "office",
        "cidr": "10.50.0.0/16",
        "online": 2,
        "total": 2,
    }
    assert body["certificate"]["status"] == "active"
    assert body["certificate"]["presence"] == "active"
    assert body["certificate"]["valid_until"]
    assert body["certificate"]["cert_renew_at"]
    assert body["certificate"]["last_seen"]
    assert body["versions"] == {
        "nebula_installed": "1.12.0",
        "nebula_latest": "1.13.0",
        "nebula_update_available": True,
        "agent_installed": "0.8.0",
        "agent_latest": "0.9.0",
        "agent_update_available": True,
        "peer_status": "outdated",
    }

    unauthorized = client.get("/api/agent/v1/info")
    assert unauthorized.status_code == 401


def test_updates_compare_peers_with_latest_registered_release(
    client, user_headers, session_factory, monkeypatch
):
    monkeypatch.setattr(
        "app.crud.updates.fetch_latest_nebula_release",
        lambda: ("1.12.0", None),
    )

    def fake_binary_info(path, version_args, name):
        return {
            "name": name,
            "installed": "0.7.0" if name == "nebula-agent" else "1.12.0",
            "sha256": "a" * 64,
            "size": 1024,
            "path": str(path),
        }

    monkeypatch.setattr("app.crud.updates._binary_info", fake_binary_info)
    monkeypatch.setattr(
        "app.crud.updates.get_agent_binary_info",
        lambda: fake_binary_info("agent", [], "nebula-agent"),
    )
    with session_factory() as session:
        ca = models.CA(name="ca", crt="crt", key_encrypted="enc:v1:x", fingerprint="fp")
        session.add(ca)
        session.flush()
        network = models.Network(name="office", cidr="10.50.0.0/16", ca_id=ca.id)
        session.add(network)
        session.flush()
        session.add(
            models.AgentRelease(
                version="0.8.2",
                manifest="{}",
                signature="sig",
                manifest_sha256="b" * 64,
            )
        )
        session.add_all(
            [
                models.Node(
                    name="old", ip="10.50.0.2", dns_name="old",
                    network_id=network.id, status="active", agent_version="0.8.0",
                ),
                models.Node(
                    name="older", ip="10.50.0.3", dns_name="older",
                    network_id=network.id, status="active", agent_version="0.7.0",
                ),
            ]
        )
        session.commit()

    resp = client.get("/api/v1/updates", headers=user_headers["admin"])
    assert resp.status_code == 200
    body = resp.json()
    assert body["nebula_agent"]["latest"] == "0.8.2"
    assert body["peers"]["outdated"] == 2
    assert body["peers"]["up_to_date"] == 0


def test_agent_state_and_host_state_are_independent():
    now = datetime.now(timezone.utc)
    peer = models.Node(
        name="hpha",
        ip="10.50.0.2",
        dns_name="hpha",
        status="active",
        last_seen=now,
        checkin_interval_seconds=15,
        agent_status="ok",
    )
    assert peer.agent_state == "active"
    peer.agent_status = "degraded"
    assert peer.agent_state == "degraded"
    peer.agent_status = "error"
    assert peer.agent_state == "error"
    peer.agent_status = "ok"
    peer.lighthouse_reachable = True
    peer.lighthouse_checked_at = now
    assert peer.host_state == "reachable"
    peer.lighthouse_reachable = False
    assert peer.host_state == "unreachable"
    peer.lighthouse_checked_at = now - timedelta(hours=1)
    assert peer.host_state == "unknown"
    peer.last_seen = now - timedelta(seconds=40)
    assert peer.agent_state == "idle"
