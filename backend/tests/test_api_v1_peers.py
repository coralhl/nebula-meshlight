"""Contract tests for peer administration endpoints."""

import base64
import hashlib

from app import models
from app.utils.crypto import encrypt_secret
from app.utils.nebula import NebulaError
from app.utils.tokens import hash_token

FAKE_CRT = (
    "-----BEGIN NEBULA CERTIFICATE-----\n"
    + base64.b64encode(b"signed-peer-cert").decode()
    + "\n-----END NEBULA CERTIFICATE-----\n"
)
FAKE_CRT_FINGERPRINT = hashlib.sha256(b"signed-peer-cert").hexdigest()


def _create_base(
    client, headers, session_factory, *, dns_domain="office.nebula"
):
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
            "dns_domain": dns_domain,
        },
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
    public_key="peer-public-key",
    groups=(),
):
    with session_factory() as session:
        peer = models.Node(
            name=name,
            ip=ip,
            dns_name=dns_name or name,
            network_id=network_id,
            status=status,
            is_lighthouse=is_lighthouse,
            is_relay=is_relay,
            lighthouse_endpoint=lighthouse_endpoint,
            public_key=public_key,
            groups=list(groups),
        )
        session.add(peer)
        session.commit()
        return peer.id


def _create_group(client, headers, network_id, name):
    resp = client.post(
        f"/api/v1/networks/{network_id}/groups",
        json={"name": name},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def test_peers_list_filters_and_pagination(
    client, user_headers, session_factory
):
    headers = user_headers["admin"]
    network_id = _create_base(client, headers, session_factory)
    group_id = _create_group(client, headers, network_id, "g1")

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
    exit_id = _create_peer(session_factory, network_id, "exit1", "10.50.0.3")
    _create_peer(
        session_factory, network_id, "disabled1", "10.50.0.4", status="disabled"
    )
    _create_peer(
        session_factory, network_id, "revoked1", "10.50.0.5", status="revoked"
    )

    patched = client.patch(
        f"/api/v1/networks/{network_id}/peers/{lh_id}",
        json={"group_ids": [group_id]},
        headers=headers,
    )
    assert patched.status_code == 200
    assert patched.json()["group_ids"] == [group_id]

    exit_route = client.post(
        f"/api/v1/networks/{network_id}/routes",
        json={
            "name": "exit",
            "kind": "exit",
            "via_peer_id": exit_id,
            "group_ids": [group_id],
        },
        headers=headers,
    )
    assert exit_route.status_code == 201, exit_route.text

    listed = client.get(
        f"/api/v1/networks/{network_id}/peers", headers=headers
    )
    assert listed.status_code == 200
    body = listed.json()
    assert body["total"] == 4
    assert {item["name"] for item in body["items"]} == {
        "lh1",
        "relay1",
        "exit1",
        "disabled1",
    }

    with_revoked = client.get(
        f"/api/v1/networks/{network_id}/peers?include_revoked=true",
        headers=headers,
    )
    assert with_revoked.json()["total"] == 5

    explicit_revoked = client.get(
        f"/api/v1/networks/{network_id}/peers?status=revoked",
        headers=headers,
    )
    assert explicit_revoked.json()["total"] == 1
    assert explicit_revoked.json()["items"][0]["name"] == "revoked1"

    by_role = {}
    for role in ("lighthouse", "relay", "exit_node"):
        resp = client.get(
            f"/api/v1/networks/{network_id}/peers?role={role}",
            headers=headers,
        )
        assert resp.status_code == 200
        by_role[role] = [item["name"] for item in resp.json()["items"]]
    assert by_role["lighthouse"] == ["lh1"]
    assert by_role["relay"] == ["relay1"]
    assert by_role["exit_node"] == ["exit1"]

    by_group = client.get(
        f"/api/v1/networks/{network_id}/peers?group_id={group_id}",
        headers=headers,
    )
    assert [item["name"] for item in by_group.json()["items"]] == ["lh1"]

    by_query = client.get(
        f"/api/v1/networks/{network_id}/peers?q=relay", headers=headers
    )
    assert [item["name"] for item in by_query.json()["items"]] == ["relay1"]

    page = client.get(
        f"/api/v1/networks/{network_id}/peers?limit=2&offset=1",
        headers=headers,
    )
    assert page.json()["total"] == 4
    assert len(page.json()["items"]) == 2

    missing = client.get("/api/v1/networks/999/peers", headers=headers)
    assert missing.status_code == 404
    assert missing.json()["code"] == "network_not_found"


def test_peer_patch_validation_and_roles(
    client, user_headers, session_factory
):
    headers = user_headers["admin"]
    network_id = _create_base(client, headers, session_factory)
    g1 = _create_group(client, headers, network_id, "g1")
    p1 = _create_peer(
        session_factory, network_id, "laptop-1", "10.50.0.2", dns_name="laptop-1"
    )
    _create_peer(
        session_factory, network_id, "tablet-1", "10.50.0.3", dns_name="tablet-1"
    )

    client.post(
        f"/api/v1/networks/{network_id}/dns-records",
        json={"name": "taken", "value": "192.168.10.5"},
        headers=headers,
    )

    dup_name = client.patch(
        f"/api/v1/networks/{network_id}/peers/{p1}",
        json={"name": "tablet-1"},
        headers=headers,
    )
    assert dup_name.status_code == 409
    assert dup_name.json()["code"] == "peer_name_conflict"

    dup_dns = client.patch(
        f"/api/v1/networks/{network_id}/peers/{p1}",
        json={"dns_name": "tablet-1"},
        headers=headers,
    )
    assert dup_dns.status_code == 409
    assert dup_dns.json()["code"] == "dns_name_conflict"

    record_dns = client.patch(
        f"/api/v1/networks/{network_id}/peers/{p1}",
        json={"dns_name": "taken"},
        headers=headers,
    )
    assert record_dns.status_code == 409

    bad_group = client.patch(
        f"/api/v1/networks/{network_id}/peers/{p1}",
        json={"group_ids": [999]},
        headers=headers,
    )
    assert bad_group.status_code == 400
    assert bad_group.json()["code"] == "group_not_in_network"

    no_endpoint = client.patch(
        f"/api/v1/networks/{network_id}/peers/{p1}",
        json={"is_lighthouse": True},
        headers=headers,
    )
    assert no_endpoint.status_code == 400
    assert no_endpoint.json()["code"] == "lighthouse_endpoint_required"

    lighthouse = client.patch(
        f"/api/v1/networks/{network_id}/peers/{p1}",
        json={
            "is_lighthouse": True,
            "lighthouse_endpoint": "vpn.example.com:4242",
            "group_ids": [g1],
            "is_relay": True,
        },
        headers=headers,
    )
    assert lighthouse.status_code == 200
    body = lighthouse.json()
    assert body["is_lighthouse"] is True
    assert body["is_relay"] is True
    assert body["lighthouse_endpoint"] == "vpn.example.com:4242"
    assert body["group_ids"] == [g1]

    network = client.get(f"/api/v1/networks/{network_id}", headers=headers)
    # DNS record creation bumped state to 2, peer patch bumped it to 3.
    assert network.json()["state_version"] == 3

    immutable = client.patch(
        f"/api/v1/networks/{network_id}/peers/{p1}",
        json={"status": "disabled"},
        headers=headers,
    )
    assert immutable.status_code == 400
    assert immutable.json()["code"] == "immutable_field"

    null_name = client.patch(
        f"/api/v1/networks/{network_id}/peers/{p1}",
        json={"name": None},
        headers=headers,
    )
    assert null_name.status_code == 422

    missing = client.patch(
        f"/api/v1/networks/{network_id}/peers/999",
        json={"name": "nope"},
        headers=headers,
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "peer_not_found"


def test_peer_disable_enable_and_revoke(
    client, user_headers, session_factory
):
    headers = user_headers["admin"]
    network_id = _create_base(client, headers, session_factory)
    active_id = _create_peer(
        session_factory, network_id, "laptop-1", "10.50.0.2"
    )
    pending_id = _create_peer(
        session_factory, network_id, "pending-1", "10.50.0.3", status="pending"
    )
    revoked_id = _create_peer(
        session_factory, network_id, "revoked-1", "10.50.0.4", status="revoked"
    )

    disabled = client.post(
        f"/api/v1/networks/{network_id}/peers/{active_id}/disable",
        headers=headers,
    )
    assert disabled.status_code == 200
    assert disabled.json()["status"] == "disabled"
    again = client.post(
        f"/api/v1/networks/{network_id}/peers/{active_id}/disable",
        headers=headers,
    )
    assert again.status_code == 200

    enabled = client.post(
        f"/api/v1/networks/{network_id}/peers/{active_id}/enable",
        headers=headers,
    )
    assert enabled.status_code == 200
    assert enabled.json()["status"] == "active"

    not_disabled = client.post(
        f"/api/v1/networks/{network_id}/peers/{pending_id}/enable",
        headers=headers,
    )
    assert not_disabled.status_code == 409
    assert not_disabled.json()["code"] == "peer_not_disabled"

    revoked = client.post(
        f"/api/v1/networks/{network_id}/peers/{revoked_id}/disable",
        headers=headers,
    )
    assert revoked.status_code == 409
    assert revoked.json()["code"] == "peer_revoked"

    record = client.post(
        f"/api/v1/networks/{network_id}/dns-records",
        json={"name": "db", "peer_id": active_id},
        headers=headers,
    )
    assert record.status_code == 201
    deleted = client.delete(
        f"/api/v1/networks/{network_id}/peers/{active_id}", headers=headers
    )
    assert deleted.status_code == 204

    with session_factory() as session:
        peer = session.get(models.Node, active_id)
        assert peer.status == "revoked"
        assert (
            session.query(models.DnsRecord)
            .filter(models.DnsRecord.peer_id == active_id)
            .count()
            == 0
        )

    again_deleted = client.delete(
        f"/api/v1/networks/{network_id}/peers/{active_id}", headers=headers
    )
    assert again_deleted.status_code == 204

    listed = client.get(
        f"/api/v1/networks/{network_id}/peers", headers=headers
    ).json()
    assert active_id not in [item["id"] for item in listed["items"]]
    detail = client.get(
        f"/api/v1/networks/{network_id}/peers/{active_id}", headers=headers
    )
    assert detail.status_code == 200
    assert detail.json()["status"] == "revoked"


def test_peer_rotate_token(client, user_headers, session_factory):
    headers = user_headers["admin"]
    network_id = _create_base(client, headers, session_factory)
    peer_id = _create_peer(
        session_factory, network_id, "laptop-1", "10.50.0.2"
    )

    rotated = client.post(
        f"/api/v1/networks/{network_id}/peers/{peer_id}/rotate-token",
        headers=headers,
    )
    assert rotated.status_code == 200
    token = rotated.json()["agent_token"]
    assert token.startswith("nbat_")

    with session_factory() as session:
        peer = session.get(models.Node, peer_id)
        assert peer.agent_token_hash == hash_token(token)
        assert peer.agent_token_hash != token

    revoked_id = _create_peer(
        session_factory, network_id, "revoked-1", "10.50.0.3", status="revoked"
    )
    denied = client.post(
        f"/api/v1/networks/{network_id}/peers/{revoked_id}/rotate-token",
        headers=headers,
    )
    assert denied.status_code == 409
    assert denied.json()["code"] == "peer_revoked"


def test_peer_reissue_certificate(
    client, user_headers, session_factory, monkeypatch
):
    headers = user_headers["admin"]
    network_id = _create_base(client, headers, session_factory)
    g1 = _create_group(client, headers, network_id, "g1")
    g2 = _create_group(client, headers, network_id, "g2")
    peer_id = _create_peer(
        session_factory, network_id, "laptop-1", "10.50.0.2"
    )

    with session_factory() as session:
        peer = session.get(models.Node, peer_id)
        group1 = session.get(models.Group, g1)
        peer.groups.append(group1)
        session.commit()

    subnet_route = client.post(
        f"/api/v1/networks/{network_id}/routes",
        json={
            "name": "lan",
            "kind": "subnet",
            "cidr": "192.168.10.0/24",
            "via_peer_id": peer_id,
            "group_ids": [g1],
        },
        headers=headers,
    )
    assert subnet_route.status_code == 201
    exit_route = client.post(
        f"/api/v1/networks/{network_id}/routes",
        json={
            "name": "exit",
            "kind": "exit",
            "via_peer_id": peer_id,
            "group_ids": [g2],
        },
        headers=headers,
    )
    assert exit_route.status_code == 201

    captured = {}

    def fake_sign(**kwargs):
        captured.update(kwargs)
        return {"crt": FAKE_CRT}

    monkeypatch.setattr("app.crud.certs.sign_host_public_key", fake_sign)

    resp = client.post(
        f"/api/v1/networks/{network_id}/peers/{peer_id}/reissue-cert",
        headers=headers,
    )
    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert body["cert_fingerprint"] == FAKE_CRT_FINGERPRINT
    assert body["valid_until"] is not None
    assert captured["name"] == "laptop-1"
    assert captured["networks"] == "10.50.0.2/16"
    assert captured["public_key"] == "peer-public-key"
    assert captured["ca_key"] == "ca-key"
    assert captured["groups"] == ["g1"]
    assert captured["unsafe_networks"] == [
        "192.168.10.0/24",
        "0.0.0.0/1",
        "128.0.0.0/1",
    ]

    with session_factory() as session:
        peer = session.get(models.Node, peer_id)
        assert peer.cert == FAKE_CRT
        assert peer.cert_fingerprint == FAKE_CRT_FINGERPRINT


def test_peer_reissue_certificate_errors(
    client, user_headers, session_factory, monkeypatch
):
    headers = user_headers["admin"]
    network_id = _create_base(client, headers, session_factory)
    peer_id = _create_peer(
        session_factory, network_id, "laptop-1", "10.50.0.2"
    )

    def fail(**kwargs):
        raise NebulaError("nebula-cert failed")

    monkeypatch.setattr("app.crud.certs.sign_host_public_key", fail)
    resp = client.post(
        f"/api/v1/networks/{network_id}/peers/{peer_id}/reissue-cert",
        headers=headers,
    )
    assert resp.status_code == 400
    assert resp.json()["code"] == "certificate_error"

    no_key_id = _create_peer(
        session_factory,
        network_id,
        "nokey",
        "10.50.0.9",
        public_key=None,
    )
    missing_key = client.post(
        f"/api/v1/networks/{network_id}/peers/{no_key_id}/reissue-cert",
        headers=headers,
    )
    assert missing_key.status_code == 400
    assert missing_key.json()["code"] == "public_key_missing"

    revoked_id = _create_peer(
        session_factory,
        network_id,
        "revoked-1",
        "10.50.0.10",
        status="revoked",
    )
    revoked = client.post(
        f"/api/v1/networks/{network_id}/peers/{revoked_id}/reissue-cert",
        headers=headers,
    )
    assert revoked.status_code == 409
    assert revoked.json()["code"] == "peer_revoked"


def test_revoked_peer_permanent_delete_keeps_blocklist(
    client, user_headers, session_factory
):
    headers = user_headers["admin"]
    network_id = _create_base(client, headers, session_factory)

    with session_factory() as session:
        peer = models.Node(
            name="old-laptop",
            ip="10.50.0.10",
            dns_name="old-laptop",
            network_id=network_id,
            status="active",
            public_key="pub",
            cert="cert",
            cert_fingerprint="old-fingerprint",
        )
        observer = models.Node(
            name="observer",
            ip="10.50.0.11",
            dns_name="observer",
            network_id=network_id,
            status="active",
            public_key="pub2",
            cert="cert2",
            cert_fingerprint="observer-fingerprint",
        )
        session.add_all([peer, observer])
        session.commit()
        peer_id, observer_id = peer.id, observer.id

    # Active peer cannot be permanently deleted.
    premature = client.delete(
        f"/api/v1/networks/{network_id}/peers/{peer_id}?permanent=true",
        headers=headers,
    )
    assert premature.status_code == 409
    assert premature.json()["code"] == "peer_not_revoked"

    # Create a resource while the peer is still active, then revoke the peer.
    # A revoked peer referenced by a resource cannot be purged.
    resource = client.post(
        f"/api/v1/networks/{network_id}/resources",
        json={
            "name": "lan",
            "kind": "cidr",
            "value": "192.168.10.0/24",
            "via_peer_id": peer_id,
        },
        headers=headers,
    )
    assert resource.status_code == 201, resource.text

    revoked = client.delete(
        f"/api/v1/networks/{network_id}/peers/{peer_id}", headers=headers
    )
    assert revoked.status_code == 204
    with session_factory() as session:
        assert session.get(models.Node, peer_id).status == "revoked"
    in_use = client.delete(
        f"/api/v1/networks/{network_id}/peers/{peer_id}?permanent=true",
        headers=headers,
    )
    assert in_use.status_code == 409
    assert in_use.json()["code"] == "peer_in_use"
    assert client.delete(
        f"/api/v1/networks/{network_id}/resources/{resource.json()['id']}",
        headers=headers,
    ).status_code == 204

    # Purge succeeds, stores the fingerprint in the blocklist, frees the name/IP.
    purged = client.delete(
        f"/api/v1/networks/{network_id}/peers/{peer_id}?permanent=true",
        headers=headers,
    )
    assert purged.status_code == 204
    with session_factory() as session:
        assert session.get(models.Node, peer_id) is None
        blocklist = session.query(models.PeerCertBlocklist).filter_by(
            network_id=network_id
        ).all()
        assert [item.fingerprint for item in blocklist] == ["old-fingerprint"]

    # Desired state for the remaining peer still blocks the deleted cert.
    state = client.get(
        f"/api/v1/networks/{network_id}/peers/{observer_id}/config",
        headers=headers,
    )
    assert state.status_code == 200
    assert "old-fingerprint" in state.json()["nebula_config"]

    # The name/IP can be reused by a new peer after deletion.
    with session_factory() as session:
        replacement = models.Node(
            name="old-laptop",
            ip="10.50.0.10",
            dns_name="old-laptop",
            network_id=network_id,
            status="active",
            public_key="pub3",
            cert="cert3",
        )
        session.add(replacement)
        session.commit()

    with session_factory() as session:
        purge_event = (
            session.query(models.AuditEvent)
            .filter_by(action="peer.purge", object_id=peer_id)
            .one()
        )
        assert purge_event.details == {"name": "old-laptop"}


def test_purge_revoked_peer_requires_step_up(
    client, user_headers, session_factory
):
    headers = user_headers["admin"]
    network_id = _create_base(client, headers, session_factory)
    peer_id = _create_peer(
        session_factory, network_id, "revoked-1", "10.50.0.12", status="revoked"
    )
    no_step_up = {k: v for k, v in headers.items() if k != "X-Step-Up-Token"}
    denied = client.delete(
        f"/api/v1/networks/{network_id}/peers/{peer_id}?permanent=true",
        headers=no_step_up,
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "step_up_required"
    with session_factory() as session:
        assert session.get(models.Node, peer_id) is not None
