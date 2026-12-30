"""Tests for resources, resource groups and resource-targeted policies."""

import base64
import hashlib

import yaml

from app import models
from app.utils.crypto import encrypt_secret

FAKE_CRT = (
    "-----BEGIN NEBULA CERTIFICATE-----\n"
    + base64.b64encode(b"resource-test-cert").decode()
    + "\n-----END NEBULA CERTIFICATE-----\n"
)
FAKE_CRT_FP = hashlib.sha256(b"resource-test-cert").hexdigest()


def _create_base(client, headers, session_factory):
    with session_factory() as session:
        ca = models.CA(
            name="corp-ca",
            crt="ca-crt",
            key_encrypted=encrypt_secret("ca-key"),
            fingerprint="fp",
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
            "dns_domain": "office.nebula",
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


def _create_peer(session_factory, network_id, name, ip, group_ids=()):
    with session_factory() as session:
        groups = (
            session.query(models.Group)
            .filter(models.Group.id.in_(list(group_ids)))
            .all()
            if group_ids
            else []
        )
        peer = models.Node(
            name=name,
            ip=ip,
            dns_name=name,
            network_id=network_id,
            status="active",
            public_key="peer-pub",
            groups=groups,
        )
        session.add(peer)
        session.commit()
        return peer.id


def _create_rg(client, headers, network_id, name):
    resp = client.post(
        f"/api/v1/networks/{network_id}/resource-groups",
        json={"name": name},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _create_resource(client, headers, network_id, via_peer_id, **overrides):
    payload = {
        "name": "lan",
        "kind": "cidr",
        "value": "192.168.10.0/24",
        "via_peer_id": via_peer_id,
    }
    payload.update(overrides)
    resp = client.post(
        f"/api/v1/networks/{network_id}/resources",
        json=payload,
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_setup_key_permanent_delete_and_purge(
    client, user_headers, session_factory
):
    headers = user_headers["admin"]
    network_id = _create_base(client, headers, session_factory)

    active = client.post(
        f"/api/v1/networks/{network_id}/setup-keys",
        json={"name": "active-key"},
        headers=headers,
    )
    assert active.status_code == 201
    active_id = active.json()["id"]

    # Active key cannot be deleted permanently.
    premature = client.delete(
        f"/api/v1/networks/{network_id}/setup-keys/{active_id}?permanent=true",
        headers=headers,
    )
    assert premature.status_code == 409
    assert premature.json()["code"] == "setup_key_not_revoked"

    # Soft revoke, then permanent delete.
    revoked = client.delete(
        f"/api/v1/networks/{network_id}/setup-keys/{active_id}",
        headers=headers,
    )
    assert revoked.status_code == 204
    purged = client.delete(
        f"/api/v1/networks/{network_id}/setup-keys/{active_id}?permanent=true",
        headers=headers,
    )
    assert purged.status_code == 204
    missing = client.delete(
        f"/api/v1/networks/{network_id}/setup-keys/{active_id}?permanent=true",
        headers=headers,
    )
    assert missing.status_code == 404

    # Bulk purge removes only revoked keys.
    keep = client.post(
        f"/api/v1/networks/{network_id}/setup-keys",
        json={"name": "keep-key"},
        headers=headers,
    )
    assert keep.status_code == 201
    for name in ("old-1", "old-2"):
        created = client.post(
            f"/api/v1/networks/{network_id}/setup-keys",
            json={"name": name},
            headers=headers,
        )
        assert created.status_code == 201
        key_id = created.json()["id"]
        client.delete(
            f"/api/v1/networks/{network_id}/setup-keys/{key_id}",
            headers=headers,
        )

    result = client.post(
        f"/api/v1/networks/{network_id}/setup-keys/purge-revoked",
        headers=headers,
    )
    assert result.status_code == 200
    assert result.json() == {"deleted": 2}

    listed = client.get(
        f"/api/v1/networks/{network_id}/setup-keys", headers=headers
    ).json()
    assert [item["name"] for item in listed["items"]] == ["keep-key"]


def test_resource_groups_and_resources_crud(
    client, user_headers, session_factory
):
    headers = user_headers["admin"]
    network_id = _create_base(client, headers, session_factory)
    gateway_id = _create_peer(session_factory, network_id, "gw", "10.50.0.2")

    rg = client.post(
        f"/api/v1/networks/{network_id}/resource-groups",
        json={"name": "apps", "description": "Internal apps"},
        headers=headers,
    )
    assert rg.status_code == 201
    rg_id = rg.json()["id"]
    duplicate_rg = client.post(
        f"/api/v1/networks/{network_id}/resource-groups",
        json={"name": "apps"},
        headers=headers,
    )
    assert duplicate_rg.status_code == 409
    assert duplicate_rg.json()["code"] == "resource_group_name_conflict"

    invalid_kind = client.post(
        f"/api/v1/networks/{network_id}/resources",
        json={
            "name": "bad",
            "kind": "domain",
            "value": "example.com",
            "via_peer_id": gateway_id,
        },
        headers=headers,
    )
    assert invalid_kind.status_code == 422

    overlap_network = client.post(
        f"/api/v1/networks/{network_id}/resources",
        json={
            "name": "overlap",
            "kind": "cidr",
            "value": "10.50.1.0/24",
            "via_peer_id": gateway_id,
        },
        headers=headers,
    )
    assert overlap_network.status_code == 400
    assert overlap_network.json()["code"] == "resource_overlaps_network"

    bad_peer = client.post(
        f"/api/v1/networks/{network_id}/resources",
        json={
            "name": "bad-peer",
            "kind": "cidr",
            "value": "192.168.11.0/24",
            "via_peer_id": 999,
        },
        headers=headers,
    )
    assert bad_peer.status_code == 400
    assert bad_peer.json()["code"] == "via_peer_not_found"

    resource = _create_resource(
        client,
        headers,
        network_id,
        gateway_id,
        resource_group_ids=[rg_id],
    )
    assert resource["value"] == "192.168.10.0/24"
    assert resource["resource_group_ids"] == [rg_id]
    resource_id = resource["id"]

    ip_resource = _create_resource(
        client,
        headers,
        network_id,
        gateway_id,
        name="printer",
        kind="ip",
        value="192.168.20.5",
    )
    assert ip_resource["value"] == "192.168.20.5"

    duplicate = client.post(
        f"/api/v1/networks/{network_id}/resources",
        json={
            "name": "lan",
            "kind": "cidr",
            "value": "192.168.30.0/24",
            "via_peer_id": gateway_id,
        },
        headers=headers,
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "resource_name_conflict"

    conflict = client.post(
        f"/api/v1/networks/{network_id}/resources",
        json={
            "name": "conflict",
            "kind": "cidr",
            "value": "192.168.10.0/25",
            "via_peer_id": gateway_id,
        },
        headers=headers,
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "resource_conflict"

    immutable = client.patch(
        f"/api/v1/networks/{network_id}/resources/{resource_id}",
        json={"kind": "ip"},
        headers=headers,
    )
    assert immutable.status_code == 400
    assert immutable.json()["code"] == "immutable_field"

    patched = client.patch(
        f"/api/v1/networks/{network_id}/resources/{resource_id}",
        json={"description": "LAN over VPN", "enabled": False},
        headers=headers,
    )
    assert patched.status_code == 200
    assert patched.json()["description"] == "LAN over VPN"
    assert patched.json()["enabled"] is False

    listed = client.get(
        f"/api/v1/networks/{network_id}/resources", headers=headers
    )
    assert listed.status_code == 200
    assert listed.json()["total"] == 2

    groups = client.get(
        f"/api/v1/networks/{network_id}/resource-groups", headers=headers
    )
    assert groups.json()["items"][0]["resource_count"] == 1

    # Resource group in use by a policy cannot be deleted.
    policy = client.post(
        f"/api/v1/networks/{network_id}/policies",
        json={
            "name": "apps-policy",
            "source_group_id": None,
            "destination_type": "resource_group",
            "resource_group_id": rg_id,
            "proto": "tcp",
            "ports": ["443"],
        },
        headers=headers,
    )
    assert policy.status_code == 201, policy.text
    group_in_use = client.delete(
        f"/api/v1/networks/{network_id}/resource-groups/{rg_id}",
        headers=headers,
    )
    assert group_in_use.status_code == 409
    assert group_in_use.json()["code"] == "resource_group_in_use"
    direct_policy = client.post(
        f"/api/v1/networks/{network_id}/policies",
        json={
            "name": "lan-direct",
            "source_group_id": None,
            "destination_type": "resource",
            "resource_id": resource_id,
            "proto": "tcp",
            "ports": ["80"],
        },
        headers=headers,
    )
    assert direct_policy.status_code == 201, direct_policy.text
    resource_in_use = client.delete(
        f"/api/v1/networks/{network_id}/resources/{resource_id}",
        headers=headers,
    )
    assert resource_in_use.status_code == 409
    assert resource_in_use.json()["code"] == "resource_in_use"


def test_resource_policy_compiles_firewall_and_routes(
    client, user_headers, session_factory
):
    headers = user_headers["admin"]
    network_id = _create_base(client, headers, session_factory)
    g1 = _create_group(client, headers, network_id, "web")
    g2 = _create_group(client, headers, network_id, "db")
    rg_id = _create_rg(client, headers, network_id, "apps")

    gateway_id = _create_peer(session_factory, network_id, "gw", "10.50.0.2")
    web_id = _create_peer(
        session_factory, network_id, "web", "10.50.0.3", group_ids=[g1]
    )
    db_id = _create_peer(
        session_factory, network_id, "db", "10.50.0.4", group_ids=[g2]
    )
    resource = _create_resource(
        client,
        headers,
        network_id,
        gateway_id,
        name="app-net",
        value="192.168.10.0/24",
        resource_group_ids=[rg_id],
    )
    resource_id = resource["id"]

    # No policy yet: gateway has no firewall rule with local_cidr, clients get no route.
    def state_for(peer_id):
        resp = client.get(
            f"/api/v1/networks/{network_id}/peers/{peer_id}/config",
            headers=headers,
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        return body, yaml.safe_load(body["nebula_config"])

    _, gw_cfg = state_for(gateway_id)
    assert not any(
        "local_cidr" in rule for rule in gw_cfg["firewall"]["inbound"]
    )
    _, web_cfg = state_for(web_id)
    assert "unsafe_routes" not in web_cfg["tun"]

    # Resource-targeted policy from web group with port restriction.
    policy = client.post(
        f"/api/v1/networks/{network_id}/policies",
        json={
            "name": "web-to-app-net",
            "source_group_id": g1,
            "destination_type": "resource",
            "resource_id": resource_id,
            "proto": "tcp",
            "ports": ["8080"],
        },
        headers=headers,
    )
    assert policy.status_code == 201, policy.text
    body = policy.json()
    assert body["destination_type"] == "resource"
    assert body["resource_id"] == resource_id
    assert body["dest_group_id"] is None

    invalid_dest = client.post(
        f"/api/v1/networks/{network_id}/policies",
        json={
            "name": "bad-dest",
            "source_group_id": g1,
            "destination_type": "resource",
            "dest_group_id": g2,
            "resource_id": resource_id,
            "proto": "tcp",
            "ports": ["80"],
        },
        headers=headers,
    )
    assert invalid_dest.status_code == 422

    _, gw_cfg = state_for(gateway_id)
    assert gw_cfg["firewall"]["inbound"] == [
        {
            "port": 8080,
            "proto": "tcp",
            "group": "web",
            "local_cidr": "192.168.10.0/24",
        }
    ]

    web_state, web_cfg = state_for(web_id)
    assert web_cfg["tun"]["unsafe_routes"] == [
        {"route": "192.168.10.0/24", "via": "10.50.0.2"}
    ]
    assert {
        (r["proto"], r.get("host"), r.get("port"))
        for r in web_cfg["firewall"]["outbound"]
    } == {("tcp", "gw", 8080)}
    assert web_state["os"]["gateway"] == {
        "enabled": False,
        "routes": [],
        "overlay_cidr": "10.50.0.0/16",
    }

    db_state, db_cfg = state_for(db_id)
    assert "unsafe_routes" not in db_cfg["tun"]
    assert not any(
        r.get("host") == "gw" for r in db_cfg["firewall"]["outbound"]
    )

    # Resource group policy applies to member resources.
    rg_policy = client.post(
        f"/api/v1/networks/{network_id}/policies",
        json={
            "name": "db-to-apps",
            "source_group_id": g2,
            "destination_type": "resource_group",
            "resource_group_id": rg_id,
            "proto": "tcp",
            "ports": ["443"],
        },
        headers=headers,
    )
    assert rg_policy.status_code == 201, rg_policy.text
    _, db_cfg = state_for(db_id)
    assert db_cfg["tun"]["unsafe_routes"] == [
        {"route": "192.168.10.0/24", "via": "10.50.0.2"}
    ]
    assert {
        (r["proto"], r.get("host"), r.get("port"))
        for r in db_cfg["firewall"]["outbound"]
    } == {("tcp", "gw", 443)}

    _, gw_cfg = state_for(gateway_id)
    assert gw_cfg["firewall"]["inbound"] == [
        {
            "port": 443,
            "proto": "tcp",
            "group": "db",
            "local_cidr": "192.168.10.0/24",
        },
        {
            "port": 8080,
            "proto": "tcp",
            "group": "web",
            "local_cidr": "192.168.10.0/24",
        },
    ]
    gw_state, _ = state_for(gateway_id)
    assert gw_state["os"]["gateway"] == {
        "enabled": True,
        "routes": ["192.168.10.0/24"],
        "overlay_cidr": "10.50.0.0/16",
    }

    # Reissue certificate includes resource subnet in unsafe_networks.
    captured = {}

    def fake_sign(**kwargs):
        captured.update(kwargs)
        return {"crt": FAKE_CRT}

    monkeypatch_target = "app.crud.certs.sign_host_public_key"
    import pytest

    monkeypatch = pytest.MonkeyPatch()
    try:
        monkeypatch.setattr(monkeypatch_target, fake_sign)
        reissue = client.post(
            f"/api/v1/networks/{network_id}/peers/{gateway_id}/reissue-cert",
            headers=headers,
        )
        assert reissue.status_code == 202, reissue.text
        assert captured["unsafe_networks"] == ["192.168.10.0/24"]
        assert reissue.json()["cert_fingerprint"] == FAKE_CRT_FP
    finally:
        monkeypatch.undo()


def test_site_to_site_gateway_peers_route_between_lans(
    client, user_headers, session_factory
):
    headers = user_headers["admin"]
    network_id = _create_base(client, headers, session_factory)
    gateways_group = _create_group(client, headers, network_id, "site-gateways")
    gw_a = _create_peer(
        session_factory,
        network_id,
        "gw-a",
        "10.50.0.2",
        group_ids=[gateways_group],
    )
    gw_b = _create_peer(
        session_factory,
        network_id,
        "gw-b",
        "10.50.0.3",
        group_ids=[gateways_group],
    )
    lan_a = _create_resource(
        client,
        headers,
        network_id,
        gw_a,
        name="lan-a",
        value="192.168.10.0/24",
    )
    lan_b = _create_resource(
        client,
        headers,
        network_id,
        gw_b,
        name="lan-b",
        value="192.168.20.0/24",
    )
    for name, resource_id in (
        ("gateways-to-lan-a", lan_a["id"]),
        ("gateways-to-lan-b", lan_b["id"]),
    ):
        policy = client.post(
            f"/api/v1/networks/{network_id}/policies",
            json={
                "name": name,
                "source_group_id": gateways_group,
                "destination_type": "resource",
                "resource_id": resource_id,
                "proto": "any",
                "ports": ["any"],
            },
            headers=headers,
        )
        assert policy.status_code == 201, policy.text

    def state_for(peer_id):
        resp = client.get(
            f"/api/v1/networks/{network_id}/peers/{peer_id}/config",
            headers=headers,
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        return body, yaml.safe_load(body["nebula_config"])

    a_state, a_cfg = state_for(gw_a)
    b_state, b_cfg = state_for(gw_b)

    # Each gateway installs the other LAN through Nebula.
    assert a_cfg["tun"]["unsafe_routes"] == [
        {"route": "192.168.20.0/24", "via": "10.50.0.3"}
    ]
    assert b_cfg["tun"]["unsafe_routes"] == [
        {"route": "192.168.10.0/24", "via": "10.50.0.2"}
    ]

    # Each gateway allows forwarded traffic from the other gateway to its LAN.
    assert {
        "port": "any",
        "proto": "any",
        "group": "site-gateways",
        "local_cidr": "192.168.10.0/24",
    } in a_cfg["firewall"]["inbound"]
    assert {
        "port": "any",
        "proto": "any",
        "host": "gw-b",
    } in a_cfg["firewall"]["outbound"]
    assert {
        "port": "any",
        "proto": "any",
        "group": "site-gateways",
        "local_cidr": "192.168.20.0/24",
    } in b_cfg["firewall"]["inbound"]
    assert {
        "port": "any",
        "proto": "any",
        "host": "gw-a",
    } in b_cfg["firewall"]["outbound"]

    # Being a routing peer enables Linux forwarding/NAT for its own LAN.
    assert a_state["os"]["gateway"] == {
        "enabled": True,
        "routes": ["192.168.10.0/24"],
        "overlay_cidr": "10.50.0.0/16",
    }
    assert b_state["os"]["gateway"] == {
        "enabled": True,
        "routes": ["192.168.20.0/24"],
        "overlay_cidr": "10.50.0.0/16",
    }
