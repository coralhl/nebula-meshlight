"""Tests for desired state compiler and agent API."""

import base64
import hashlib
import re
from datetime import datetime, timedelta, timezone

import yaml

from app import models
from app.utils.crypto import encrypt_secret
from app.utils.tokens import hash_token

FAKE_CA_CRT = (
    "-----BEGIN NEBULA CERTIFICATE-----\n"
    + base64.b64encode(b"fake-ca").decode()
    + "\n-----END NEBULA CERTIFICATE-----\n"
)
FAKE_PEER_CRT = (
    "-----BEGIN NEBULA CERTIFICATE-----\n"
    + base64.b64encode(b"fake-peer").decode()
    + "\n-----END NEBULA CERTIFICATE-----\n"
)
FAKE_PEER_FP = hashlib.sha256(b"fake-peer").hexdigest()
STATE_HASH_PATTERN = re.compile(r"^sha256:[0-9a-f]{64}$")


def _create_base(client, headers, session_factory, *, dns_domain="office.nebula"):
    with session_factory() as session:
        ca = models.CA(
            name="corp-ca",
            crt=FAKE_CA_CRT,
            key_encrypted=encrypt_secret("ca-key"),
            fingerprint="ca-fp",
        )
        session.add(ca)
        session.commit()
        ca_id = ca.id
    resp = client.post(
        "/api/v1/networks",
        json={
            "name": "office",
            "cidr": "10.50.0.0/16",
            "ca_id": ca_id,
            "dns_domain": dns_domain,
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _create_group(client, headers, network_id, name):
    resp = client.post(
        f"/api/v1/networks/{network_id}/groups",
        json={"name": name},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _create_peer(
    session_factory,
    network_id,
    name,
    ip,
    *,
    dns_name=None,
    status="active",
    is_lighthouse=False,
    is_relay=False,
    lighthouse_endpoint=None,
    cert_fingerprint=None,
    group_ids=(),
):
    with session_factory() as session:
        groups = (
            session.query(models.Group)
            .filter(models.Group.id.in_(sorted(group_ids)))
            .all()
            if group_ids
            else []
        )
        peer = models.Node(
            name=name,
            ip=ip,
            dns_name=dns_name or name,
            network_id=network_id,
            status=status,
            is_lighthouse=is_lighthouse,
            is_relay=is_relay,
            lighthouse_endpoint=lighthouse_endpoint,
            cert_fingerprint=cert_fingerprint,
            public_key="peer-public-key",
            groups=groups,
        )
        session.add(peer)
        session.commit()
        return peer.id


def _create_setup_key(client, headers, network_id, **payload):
    body = {"name": "laptops"}
    body.update(payload)
    resp = client.post(
        f"/api/v1/networks/{network_id}/setup-keys",
        json=body,
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_desired_state_compiler_topology_policies_routes_dns(
    client, user_headers, session_factory
):
    headers = user_headers["admin"]
    network_id = _create_base(client, headers, session_factory)
    g1 = _create_group(client, headers, network_id, "web")
    g2 = _create_group(client, headers, network_id, "db")
    g3 = _create_group(client, headers, network_id, "exit-users")

    lh_id = _create_peer(
        session_factory,
        network_id,
        "lh1",
        "10.50.0.1",
        is_lighthouse=True,
        lighthouse_endpoint="vpn.example.com:4242",
    )
    relay_id = _create_peer(
        session_factory, network_id, "relay1", "10.50.0.2", is_relay=True
    )
    web_id = _create_peer(
        session_factory, network_id, "web", "10.50.0.3", group_ids=[g1]
    )
    db_id = _create_peer(
        session_factory,
        network_id,
        "db",
        "10.50.0.4",
        group_ids=[g2, g3],
    )
    exit_id = _create_peer(
        session_factory, network_id, "exit1", "10.50.0.5", group_ids=[g3]
    )
    _create_peer(
        session_factory,
        network_id,
        "old",
        "10.50.0.6",
        status="revoked",
        cert_fingerprint="revoked-fp",
    )

    policy = client.post(
        f"/api/v1/networks/{network_id}/policies",
        json={
            "name": "web-to-db",
            "source_group_id": g1,
            "dest_group_id": g2,
            "proto": "tcp",
            "ports": ["5432"],
        },
        headers=headers,
    )
    assert policy.status_code == 201, policy.text

    subnet_route = client.post(
        f"/api/v1/networks/{network_id}/routes",
        json={
            "name": "lan",
            "kind": "subnet",
            "cidr": "192.168.10.0/24",
            "via_peer_id": web_id,
            "group_ids": [g1, g2],
        },
        headers=headers,
    )
    assert subnet_route.status_code == 201, subnet_route.text
    exit_route = client.post(
        f"/api/v1/networks/{network_id}/routes",
        json={
            "name": "internet",
            "kind": "exit",
            "via_peer_id": exit_id,
            "group_ids": [g3],
        },
        headers=headers,
    )
    assert exit_route.status_code == 201, exit_route.text

    dns_record = client.post(
        f"/api/v1/networks/{network_id}/dns-records",
        json={"name": "app", "value": "192.168.10.20"},
        headers=headers,
    )
    assert dns_record.status_code == 201, dns_record.text

    def get_state(peer_id):
        resp = client.get(
            f"/api/v1/networks/{network_id}/peers/{peer_id}/config",
            headers=headers,
        )
        assert resp.status_code == 200, resp.text
        return resp.json()

    web_state = get_state(web_id)
    assert STATE_HASH_PATTERN.fullmatch(web_state["state_hash"])
    web_cfg = yaml.safe_load(web_state["nebula_config"])

    assert web_cfg["lighthouse"] == {"am_lighthouse": False, "hosts": ["10.50.0.1"]}
    assert web_cfg["static_host_map"] == {
        "10.50.0.1": ["vpn.example.com:4242"]
    }
    assert web_cfg["relay"] == {
        "relays": ["10.50.0.2"],
        "am_relay": False,
        "use_relays": True,
    }
    assert web_cfg["pki"]["blocklist"] == ["revoked-fp"]
    assert "unsafe_routes" not in web_cfg["tun"]
    assert web_cfg["firewall"]["outbound"] == [
        {"port": 5432, "proto": "tcp", "group": "db"},
        {"port": 53, "proto": "tcp", "host": "lh1"},
        {"port": 53, "proto": "udp", "host": "lh1"},
    ]
    assert web_cfg["firewall"]["inbound"] == [
        {"port": "any", "proto": "any", "group": "db", "local_cidr": "192.168.10.0/24"},
        {"port": "any", "proto": "any", "group": "web", "local_cidr": "192.168.10.0/24"},
        {"port": "any", "proto": "icmp", "host": "lh1"},
    ]
    assert web_state["probe_targets"] == []
    assert web_state["dns"] == {
        "role": "client",
        "domain": "office.nebula",
        "servers": ["10.50.0.1"],
        "listen": None,
        "records": [],
    }
    assert web_state["os"]["resolver"] == {
        "mechanism": "systemd-resolved",
        "domain": "office.nebula",
        "servers": ["10.50.0.1"],
    }
    assert web_state["os"]["gateway"] == {
        "enabled": True,
        "routes": ["192.168.10.0/24"],
        "overlay_cidr": "10.50.0.0/16",
    }
    assert web_state["os"]["exit_node"] == {
        "enabled": False,
        "via": None,
        "exclude": [],
    }

    db_state = get_state(db_id)
    db_cfg = yaml.safe_load(db_state["nebula_config"])
    assert db_cfg["tun"]["unsafe_routes"] == [
        {"route": "0.0.0.0/1", "via": "10.50.0.5", "install": False},
        {"route": "128.0.0.0/1", "via": "10.50.0.5", "install": False},
        {"route": "192.168.10.0/24", "via": "10.50.0.3"},
    ]
    assert db_cfg["firewall"]["inbound"] == [
        {"port": 5432, "proto": "tcp", "group": "web"},
        {"port": "any", "proto": "icmp", "host": "lh1"},
    ]
    # Outbound: two route gateways, DNS, and no policy outbound (db is not source web).
    assert {
        (r["proto"], r.get("host"), r.get("port"))
        for r in db_cfg["firewall"]["outbound"]
    } == {
        ("tcp", "lh1", 53),
        ("udp", "lh1", 53),
        ("any", "web", "any"),
        ("any", "exit1", "any"),
    }
    assert db_state["os"]["exit_node"] == {
        "enabled": True,
        "via": "10.50.0.5",
        "exclude": ["vpn.example.com:4242"],
    }
    assert db_state["os"]["gateway"] == {
        "enabled": False,
        "routes": [],
        "overlay_cidr": "10.50.0.0/16",
    }

    lh_state = get_state(lh_id)
    lh_cfg = yaml.safe_load(lh_state["nebula_config"])
    assert lh_cfg["lighthouse"] == {"am_lighthouse": True, "hosts": []}
    assert lh_cfg["static_host_map"] == {}
    lh_inbound = lh_cfg["firewall"]["inbound"]
    lh_outbound = lh_cfg["firewall"]["outbound"]
    for dns_rule in (
        {"port": 53, "proto": "tcp", "host": "any"},
        {"port": 53, "proto": "udp", "host": "any"},
    ):
        assert dns_rule in lh_inbound
    for peer_name in ("relay1", "web", "db", "exit1"):
        icmp_rule = {"port": "any", "proto": "icmp", "host": peer_name}
        assert icmp_rule in lh_inbound
        assert icmp_rule in lh_outbound
    icmp_inbound = [
        rule for rule in lh_inbound if rule.get("proto") == "icmp"
    ]
    assert all(rule["host"] != "lh1" for rule in icmp_inbound)
    assert all(rule["host"] != "old" for rule in icmp_inbound)
    lh_targets = {item["peer_id"] for item in lh_state["probe_targets"]}
    assert web_id in lh_targets and db_id in lh_targets and lh_id not in lh_targets
    assert all(set(item) == {"peer_id", "ip"} for item in lh_state["probe_targets"])
    assert lh_state["dns"]["role"] == "server"
    assert lh_state["dns"]["listen"] == "10.50.0.1:53"
    fqdns = [record["fqdn"] for record in lh_state["dns"]["records"]]
    assert "web.office.nebula" in fqdns
    assert "app.office.nebula" in fqdns
    assert "old.office.nebula" not in fqdns

    relay_state = get_state(relay_id)
    relay_cfg = yaml.safe_load(relay_state["nebula_config"])
    assert relay_cfg["relay"] == {"am_relay": True}

    # Deterministic hash for identical state.
    assert get_state(web_id)["state_hash"] == web_state["state_hash"]
    assert get_state(web_id)["state_version"] == web_state["state_version"]

    # Preview is admin-only.
    user_resp = client.get(
        f"/api/v1/networks/{network_id}/peers/{web_id}/config",
        headers=user_headers["user"],
    )
    assert user_resp.status_code == 403


def test_enroll_allocates_ip_and_consumes_setup_key(
    client, user_headers, session_factory, monkeypatch
):
    headers = user_headers["admin"]
    network_id = _create_base(client, headers, session_factory)
    group_id = _create_group(client, headers, network_id, "laptops")
    _create_peer(
        session_factory,
        network_id,
        "lh1",
        "10.50.0.1",
        is_lighthouse=True,
        lighthouse_endpoint="vpn.example.com:4242",
    )

    client.post(
        f"/api/v1/networks/{network_id}/dns-records",
        json={"name": "web", "value": "192.168.10.20"},
        headers=headers,
    )

    mutable_certs = []

    def fake_sign(**kwargs):
        mutable_certs.append(kwargs)
        return {"crt": FAKE_PEER_CRT}

    monkeypatch.setattr("app.crud.certs.sign_host_public_key", fake_sign)

    setup_key = _create_setup_key(
        client,
        headers,
        network_id,
        name="laptops-key",
        default_group_id=group_id,
    )
    raw_key = setup_key["key"]

    payload = {
        "setup_key": raw_key,
        "name": "laptop-1",
        "hostname": "laptop-1.local",
        "public_key": "agent-public-key",
        "os": "linux",
        "arch": "amd64",
        "os_version": "Arch Linux",
        "kernel_version": "7.3.9-arch1-1",
        "agent_version": "0.1.0",
    }
    enrolled = client.post("/api/agent/v1/enroll", json=payload)
    assert enrolled.status_code == 201, enrolled.text
    body = enrolled.json()
    assert body["network_id"] == network_id
    token = body["agent_token"]
    assert token.startswith("nbat_")
    state = body["state"]
    assert state["peer"]["name"] == "laptop-1"
    assert state["peer"]["ip"] == "10.50.0.2"
    assert state["cert"] == FAKE_PEER_CRT
    assert state["ca_crt"] == FAKE_CA_CRT
    assert STATE_HASH_PATTERN.fullmatch(state["state_hash"])

    with session_factory() as session:
        peer = session.get(models.Node, body["peer_id"])
        assert peer.status == "active"
        assert peer.dns_name == "laptop-1"
        assert peer.agent_token_hash == hash_token(token)
        assert peer.cert_fingerprint == FAKE_PEER_FP
        assert peer.os == "linux"
        assert peer.arch == "amd64"
        assert peer.os_version == "Arch Linux"
        assert peer.kernel_version == "7.3.9-arch1-1"
        assert [group.name for group in peer.groups] == ["laptops"]
        key = session.get(models.SetupKey, setup_key["id"])
        assert key.uses == 1

    # One-time setup key cannot be reused.
    reused = client.post("/api/agent/v1/enroll", json=payload)
    assert reused.status_code == 401
    assert reused.json()["code"] == "setup_key_invalid"

    # New key, duplicate peer name.
    second_key = _create_setup_key(
        client, headers, network_id, name="second"
    )
    duplicate = client.post(
        "/api/agent/v1/enroll",
        json={**payload, "setup_key": second_key["key"]},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "peer_name_conflict"

    # dns_name generation avoids collision with an existing DNS record.
    dns_name = "web"
    third_key = _create_setup_key(client, headers, network_id, name="third")
    dns_peer = client.post(
        "/api/agent/v1/enroll",
        json={
            **payload,
            "setup_key": third_key["key"],
            "name": dns_name,
        },
    )
    assert dns_peer.status_code == 201, dns_peer.text
    assert dns_peer.json()["state"]["peer"]["ip"] == "10.50.0.3"
    with session_factory() as session:
        peer = session.get(models.Node, dns_peer.json()["peer_id"])
        assert peer.dns_name == "web-2"

    # Reusable key honors max_uses.
    reusable = _create_setup_key(
        client,
        headers,
        network_id,
        name="reusable",
        reusable=True,
        max_uses=2,
    )
    for index in range(2):
        resp = client.post(
            "/api/agent/v1/enroll",
            json={
                **payload,
                "setup_key": reusable["key"],
                "name": f"reusable-{index}",
            },
        )
        assert resp.status_code == 201, resp.text
    exhausted = client.post(
        "/api/agent/v1/enroll",
        json={
            **payload,
            "setup_key": reusable["key"],
            "name": "reusable-3",
        },
    )
    assert exhausted.status_code == 401

    # Expired and revoked keys are rejected.
    with session_factory() as session:
        expired_key = models.SetupKey(
            network_id=network_id,
            name="expired",
            key_hash=hash_token("nbsk_" + "e" * 32),
            expires_at=datetime.now(timezone.utc) - timedelta(hours=1),
        )
        session.add(expired_key)
        session.commit()
    expired = client.post(
        "/api/agent/v1/enroll",
        json={
            **payload,
            "setup_key": "nbsk_" + "e" * 32,
            "name": "expired-peer",
        },
    )
    assert expired.status_code == 401

    revoked_key = _create_setup_key(
        client, headers, network_id, name="revoked"
    )
    client.delete(
        f"/api/v1/networks/{network_id}/setup-keys/{revoked_key['id']}",
        headers=headers,
    )
    revoked = client.post(
        "/api/agent/v1/enroll",
        json={
            **payload,
            "setup_key": revoked_key["key"],
            "name": "revoked-peer",
        },
    )
    assert revoked.status_code == 401


def test_agent_heartbeat_and_state_etag(
    client, user_headers, session_factory, monkeypatch
):
    headers = user_headers["admin"]
    network_id = _create_base(client, headers, session_factory)
    setup_key = _create_setup_key(client, headers, network_id)
    monkeypatch.setattr(
        "app.crud.certs.sign_host_public_key",
        lambda **kwargs: {"crt": FAKE_PEER_CRT},
    )
    enrolled = client.post(
        "/api/agent/v1/enroll",
        json={
            "setup_key": setup_key["key"],
            "name": "laptop-1",
            "hostname": "laptop-1.local",
            "public_key": "public",
            "os": "linux",
            "agent_version": "0.1.0",
        },
    )
    assert enrolled.status_code == 201, enrolled.text
    body = enrolled.json()
    token = body["agent_token"]
    agent_headers = {"Authorization": f"Bearer {token}"}
    initial_state = body["state"]
    peer_id = body["peer_id"]

    state_resp = client.get("/api/agent/v1/state", headers=agent_headers)
    assert state_resp.status_code == 200
    assert state_resp.headers["ETag"] == f'"{initial_state["state_hash"]}"'
    assert state_resp.headers["Cache-Control"] == "no-store"
    assert state_resp.json()["state_hash"] == initial_state["state_hash"]

    not_modified = client.get(
        "/api/agent/v1/state",
        headers={**agent_headers, "If-None-Match": state_resp.headers["ETag"]},
    )
    assert not_modified.status_code == 304
    assert not_modified.content == b""

    weak_not_modified = client.get(
        "/api/agent/v1/state",
        headers={
            **agent_headers,
            "If-None-Match": f'W/"{initial_state["state_hash"]}"',
        },
    )
    assert weak_not_modified.status_code == 304

    heartbeat_payload = {
        "applied_state_version": initial_state["state_version"],
        "applied_state_hash": initial_state["state_hash"],
        "agent_version": "0.1.0",
        "hostname": "laptop-1.local",
        "os": "linux",
        "arch": "amd64",
        "os_version": "Arch Linux",
        "kernel_version": "7.3.9-arch1-1",
        "status": "ok",
        "last_error": None,
        "telemetry": {"peers_connected": 1},
        "logs": [
            "time=2026-12-30T00:00:00Z level=INFO msg=\"agent started\" version=0.3.0",
            "time=2026-12-30T00:00:01Z level=INFO msg=\"desired state applied\" state_version=1",
        ],
    }
    hb = client.post(
        "/api/agent/v1/heartbeat",
        json=heartbeat_payload,
        headers=agent_headers,
    )
    assert hb.status_code == 200, hb.text
    hb_body = hb.json()
    assert hb_body["has_update"] is False
    assert hb_body["state_version"] == initial_state["state_version"]
    assert hb_body["state_hash"] == initial_state["state_hash"]
    assert hb_body["next_poll_seconds"] == 15

    with session_factory() as session:
        peer = session.get(models.Node, peer_id)
        assert peer.last_seen is not None
        assert peer.agent_status == "ok"
        assert peer.applied_state_hash == initial_state["state_hash"]
        assert peer.applied_state_version == initial_state["state_version"]
        assert peer.last_error is None
        assert peer.os == "linux"
        assert peer.arch == "amd64"
        assert peer.os_version == "Arch Linux"
        assert peer.kernel_version == "7.3.9-arch1-1"
        assert peer.agent_logs == heartbeat_payload["logs"]

    logs_resp = client.get(
        f"/api/v1/networks/{network_id}/peers/{peer_id}/logs",
        headers=headers,
    )
    assert logs_resp.status_code == 200, logs_resp.text
    assert logs_resp.json() == {
        "peer_id": peer_id,
        "lines": heartbeat_payload["logs"],
    }
    denied_logs = client.get(
        f"/api/v1/networks/{network_id}/peers/{peer_id}/logs",
        headers=user_headers["user"],
    )
    assert denied_logs.status_code == 403

    # Empty heartbeat fields do not wipe the stored tail or platform info.
    client.post(
        "/api/agent/v1/heartbeat",
        json={
            k: v
            for k, v in heartbeat_payload.items()
            if k not in ("logs", "os", "arch", "os_version", "kernel_version")
        },
        headers=agent_headers,
    )
    with session_factory() as session:
        peer = session.get(models.Node, peer_id)
        assert peer.agent_logs == heartbeat_payload["logs"]
        assert peer.os == "linux"
        assert peer.arch == "amd64"
        assert peer.os_version == "Arch Linux"
        assert peer.kernel_version == "7.3.9-arch1-1"

    policy = client.post(
        f"/api/v1/networks/{network_id}/policies",
        json={"name": "allow-all", "proto": "any", "ports": ["any"]},
        headers=headers,
    )
    assert policy.status_code == 201

    hb_update = client.post(
        "/api/agent/v1/heartbeat",
        json=heartbeat_payload,
        headers=agent_headers,
    )
    assert hb_update.status_code == 200
    update_body = hb_update.json()
    assert update_body["has_update"] is True
    assert update_body["state_hash"] != initial_state["state_hash"]
    assert (
        update_body["state_version"] == initial_state["state_version"] + 1
    )

    fresh = client.get(
        "/api/agent/v1/state",
        headers={**agent_headers, "If-None-Match": f'"{initial_state["state_hash"]}"'},
    )
    assert fresh.status_code == 200
    assert fresh.json()["state_hash"] == update_body["state_hash"]

    # Invalid token.
    bad_token = client.get(
        "/api/agent/v1/state",
        headers={"Authorization": "Bearer invalid"},
    )
    assert bad_token.status_code == 401
    assert bad_token.json()["code"] == "unauthorized"

    # Disabled and revoked peers are blocked.
    client.post(
        f"/api/v1/networks/{network_id}/peers/{peer_id}/disable",
        headers=headers,
    )
    disabled = client.get("/api/agent/v1/state", headers=agent_headers)
    assert disabled.status_code == 403
    assert disabled.json()["code"] == "peer_disabled"

    client.delete(
        f"/api/v1/networks/{network_id}/peers/{peer_id}", headers=headers
    )
    revoked = client.get("/api/agent/v1/state", headers=agent_headers)
    assert revoked.status_code == 403
    assert revoked.json()["code"] == "peer_revoked"
