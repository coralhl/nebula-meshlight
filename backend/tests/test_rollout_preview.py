"""Tests for the read-only rollout target preview endpoint."""

import base64
import hashlib
import json

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app import models
from app.utils.tokens import hash_token

PREVIEW_URL = "/api/v1/updates/rollouts/preview"

TOP_LEVEL_KEYS = {
    "release_id",
    "release_version",
    "network_id",
    "network_name",
    "group_id",
    "group_name",
    "canary_percent",
    "candidate_count",
    "canary_count",
    "unsupported_count",
    "previous_release_id",
    "previous_release_version",
    "active_rollout_id",
    "candidates",
}

CANDIDATE_KEYS = {
    "peer_id",
    "peer_name",
    "network_id",
    "network_name",
    "os",
    "arch",
    "agent_version",
    "already_on_release",
}


def _keypair():
    private = Ed25519PrivateKey.generate()
    public = private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    return private, base64.b64encode(public).decode()


def _write_release(root, version, private, platforms=(("linux", "amd64"),)):
    release_dir = root / version
    release_dir.mkdir(parents=True, exist_ok=True)
    artifacts = []
    for os_name, arch in platforms:
        filename = f"nebula-agent-{os_name}-{arch}"
        content = f"agent-binary-{version}-{os_name}-{arch}".encode()
        (release_dir / filename).write_bytes(content)
        artifacts.append(
            {
                "os": os_name,
                "arch": arch,
                "filename": filename,
                "sha256": hashlib.sha256(content).hexdigest(),
                "size": len(content),
            }
        )
    manifest = {
        "schema": 1,
        "version": version,
        "published_at": "2026-12-30T20:00:00Z",
        "artifacts": artifacts,
    }
    raw = json.dumps(manifest, sort_keys=True, separators=(",", ":"))
    signature = base64.b64encode(private.sign(raw.encode())).decode()
    (release_dir / "manifest.json").write_text(raw)
    (release_dir / "manifest.json.signature").write_text(signature + "\n")
    return raw, signature, artifacts


def _register_releases(client, admin, monkeypatch, tmp_path, specs):
    private, public_b64 = _keypair()
    monkeypatch.setenv("NML_RELEASES_DIR", str(tmp_path))
    monkeypatch.setenv("NML_RELEASE_PUBLIC_KEY", public_b64)
    for version, platforms in specs.items():
        _write_release(tmp_path, version, private, platforms=platforms)
    scan = client.post("/api/v1/updates/releases/scan", headers=admin)
    assert scan.status_code == 200, scan.text
    return {item["version"]: item for item in scan.json()["releases"]}


def _setup_network(session_factory, name="office", cidr="10.50.0.0/16"):
    with session_factory() as session:
        ca = models.CA(
            name=f"ca-{name}",
            crt="crt",
            key_encrypted="enc:v1:x",
            fingerprint=f"fp-{name}",
        )
        session.add(ca)
        session.flush()
        network = models.Network(name=name, cidr=cidr, ca_id=ca.id)
        session.add(network)
        session.commit()
        return network.id


def _create_peer(
    session_factory,
    network_id,
    name,
    ip,
    *,
    agent_version="0.8.0",
    os_name="linux",
    arch="amd64",
    token=None,
    status="active",
):
    with session_factory() as session:
        peer = models.Node(
            name=name,
            ip=ip,
            dns_name=name,
            network_id=network_id,
            status=status,
            public_key="pub",
            agent_version=agent_version,
            os=os_name,
            arch=arch,
            agent_token_hash=hash_token(token) if token else None,
        )
        session.add(peer)
        session.commit()
        return peer.id


def _create_group(session_factory, network_id, name, peer_ids=()):
    with session_factory() as session:
        group = models.Group(network_id=network_id, name=name)
        session.add(group)
        session.flush()
        for peer_id in peer_ids:
            peer = session.get(models.Node, peer_id)
            group.peers.append(peer)
        session.commit()
        return group.id


def _row_counts(session_factory):
    with session_factory() as session:
        return {
            "rollouts": session.query(models.AgentRollout).count(),
            "targets": session.query(models.AgentRolloutTarget).count(),
            "audit": session.query(models.AuditEvent).count(),
        }


def test_preview_scopes_all_network_network_id_and_group_id(
    client, user_headers, session_factory, monkeypatch, tmp_path
):
    admin = user_headers["admin"]
    releases = _register_releases(
        client,
        admin,
        monkeypatch,
        tmp_path,
        {"0.9.0": (("linux", "amd64"), ("windows", "amd64"))},
    )
    release_id = releases["0.9.0"]["id"]

    net1 = _setup_network(session_factory, "office1", "10.50.0.0/16")
    net2 = _setup_network(session_factory, "office2", "10.60.0.0/16")
    # Insert in non-alphabetical name order to verify (network_id, peer_name) sorting.
    p_zeta = _create_peer(session_factory, net1, "zeta", "10.50.0.2")
    p_alpha = _create_peer(session_factory, net1, "alpha", "10.50.0.3", os_name="windows")
    p_group = _create_peer(session_factory, net1, "member", "10.50.0.4")
    p_unsup_group = _create_peer(
        session_factory, net1, "arm-member", "10.50.0.5", os_name="windows", arch="arm64"
    )
    q_other = _create_peer(session_factory, net2, "other-net", "10.60.0.2")
    group_id = _create_group(
        session_factory, net1, "canary-group", [p_group, p_alpha, p_unsup_group]
    )

    # All networks scope.
    resp = client.post(PREVIEW_URL, headers=admin, json={"release_id": release_id})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert set(body) == TOP_LEVEL_KEYS
    assert body["network_id"] is None
    assert body["network_name"] is None
    assert body["group_id"] is None
    assert body["group_name"] is None
    assert body["release_id"] == release_id
    assert body["release_version"] == "0.9.0"
    assert body["candidate_count"] == 4
    assert body["unsupported_count"] == 1
    assert body["active_rollout_id"] is None
    # Only one release exists, so there is no previous release to roll back to.
    assert body["previous_release_id"] is None
    assert body["previous_release_version"] is None
    # Sorted by (network_id, peer_name).
    assert [item["peer_name"] for item in body["candidates"]] == [
        "alpha",
        "member",
        "zeta",
        "other-net",
    ]
    assert [item["network_id"] for item in body["candidates"]] == [
        net1,
        net1,
        net1,
        net2,
    ]
    assert {p_zeta, p_alpha, p_group, q_other} == {
        item["peer_id"] for item in body["candidates"]
    }

    # Specific network_id scope.
    resp = client.post(
        PREVIEW_URL, headers=admin, json={"release_id": release_id, "network_id": net1}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["network_id"] == net1
    assert body["network_name"] == "office1"
    assert body["candidate_count"] == 3
    assert body["unsupported_count"] == 1
    assert {item["network_id"] for item in body["candidates"]} == {net1}
    assert {item["network_name"] for item in body["candidates"]} == {"office1"}

    # group_id without network_id resolves network_id from the group.
    resp = client.post(
        PREVIEW_URL, headers=admin, json={"release_id": release_id, "group_id": group_id}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["network_id"] == net1
    assert body["network_name"] == "office1"
    assert body["group_id"] == group_id
    assert body["group_name"] == "canary-group"
    assert body["candidate_count"] == 2
    assert body["unsupported_count"] == 1
    assert {item["peer_name"] for item in body["candidates"]} == {"alpha", "member"}
    for item in body["candidates"]:
        assert set(item) == CANDIDATE_KEYS

    # Explicit matching network_id + group_id agrees with group-only scope.
    resp_both = client.post(
        PREVIEW_URL,
        headers=admin,
        json={"release_id": release_id, "network_id": net1, "group_id": group_id},
    )
    assert resp_both.status_code == 200
    assert resp_both.json() == body


def test_preview_platforms_peer_status_and_auth(
    client, user_headers, session_factory, monkeypatch, tmp_path
):
    admin = user_headers["admin"]
    releases = _register_releases(
        client,
        admin,
        monkeypatch,
        tmp_path,
        {"0.9.0": (("linux", "amd64"), ("windows", "amd64"))},
    )
    release_id = releases["0.9.0"]["id"]
    net = _setup_network(session_factory)

    lin_old = _create_peer(
        session_factory, net, "lin-old", "10.50.0.2", agent_version="0.8.0"
    )
    lin_new = _create_peer(
        session_factory, net, "lin-new", "10.50.0.3", agent_version="0.9.0"
    )
    win_old = _create_peer(
        session_factory, net, "win-old", "10.50.0.4", os_name="windows", agent_version="0.7.5"
    )
    _create_peer(session_factory, net, "os-none", "10.50.0.5", os_name=None)
    _create_peer(
        session_factory, net, "win-arm", "10.50.0.6", os_name="windows", arch="arm64"
    )
    # Non-active peers are excluded from both candidates and unsupported_count.
    _create_peer(session_factory, net, "disabled", "10.50.0.7", status="disabled")
    _create_peer(session_factory, net, "revoked", "10.50.0.8", status="revoked")
    _create_peer(
        session_factory, net, "pending-arm", "10.50.0.9", os_name="windows", arch="arm64", status="pending"
    )

    # Admin token without step-up works.
    no_step_up = {k: v for k, v in admin.items() if k != "X-Step-Up-Token"}
    resp = client.post(
        PREVIEW_URL, headers=no_step_up, json={"release_id": release_id}
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["candidate_count"] == 3
    assert body["unsupported_count"] == 2
    by_name = {item["peer_name"]: item for item in body["candidates"]}
    assert set(by_name) == {"lin-old", "lin-new", "win-old"}

    assert by_name["lin-old"] == {
        "peer_id": lin_old,
        "peer_name": "lin-old",
        "network_id": net,
        "network_name": "office",
        "os": "linux",
        "arch": "amd64",
        "agent_version": "0.8.0",
        "already_on_release": False,
    }
    assert by_name["lin-new"]["peer_id"] == lin_new
    assert by_name["lin-new"]["already_on_release"] is True
    assert by_name["win-old"]["peer_id"] == win_old
    assert by_name["win-old"]["os"] == "windows"
    assert by_name["win-old"]["arch"] == "amd64"
    assert by_name["win-old"]["agent_version"] == "0.7.5"

    # Non-admin and unauthenticated callers are rejected.
    assert client.post(
        PREVIEW_URL, headers=user_headers["user"], json={"release_id": release_id}
    ).status_code == 403
    assert client.post(PREVIEW_URL, json={"release_id": release_id}).status_code == 401


def test_preview_canary_rounding_and_empty_scope(
    client, user_headers, session_factory, monkeypatch, tmp_path
):
    admin = user_headers["admin"]
    releases = _register_releases(
        client, admin, monkeypatch, tmp_path, {"0.9.0": (("linux", "amd64"),)}
    )
    release_id = releases["0.9.0"]["id"]
    net = _setup_network(session_factory)

    # 12 active eligible peers: 15% -> ceil(1.8) = 2 (not truncated/rounded to 1).
    for idx in range(12):
        _create_peer(session_factory, net, f"peer-{idx:02d}", f"10.50.1.{idx + 1}")
    resp = client.post(
        PREVIEW_URL,
        headers=admin,
        json={"release_id": release_id, "network_id": net, "canary_percent": 15},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["canary_percent"] == 15
    assert body["candidate_count"] == 12
    assert body["canary_count"] == 2
    # candidates lists every eligible peer, not only the canary slice.
    assert len(body["candidates"]) == 12

    # 2 peers at 10% -> max(1, ceil(0.2)) = 1 via group scope.
    pair_group = _create_group(
        session_factory,
        net,
        "pair",
        [],
    )
    with session_factory() as session:
        peers = session.query(models.Node).order_by(models.Node.id).limit(2).all()
        group = session.get(models.Group, pair_group)
        group.peers.extend(peers)
        session.commit()
    resp = client.post(
        PREVIEW_URL,
        headers=admin,
        json={
            "release_id": release_id,
            "group_id": pair_group,
            "canary_percent": 10,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["candidate_count"] == 2
    assert body["canary_count"] == 1
    assert len(body["candidates"]) == 2

    # 100% -> all candidates.
    resp = client.post(
        PREVIEW_URL,
        headers=admin,
        json={"release_id": release_id, "network_id": net, "canary_percent": 100},
    )
    assert resp.json()["canary_count"] == 12

    # Empty scope (only unsupported and non-active peers): HTTP 200 with zero counts.
    empty_net = _setup_network(session_factory, "empty-net", "10.70.0.0/16")
    _create_peer(session_factory, empty_net, "unsupported", "10.70.0.2", os_name="darwin")
    _create_peer(session_factory, empty_net, "disabled", "10.70.0.3", status="disabled")
    resp = client.post(
        PREVIEW_URL,
        headers=admin,
        json={"release_id": release_id, "network_id": empty_net, "canary_percent": 25},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["candidate_count"] == 0
    assert body["canary_count"] == 0
    assert body["unsupported_count"] == 1
    assert body["candidates"] == []

    # Create still rejects the same empty scope (create behavior preserved).
    create = client.post(
        "/api/v1/updates/rollouts",
        headers=admin,
        json={"release_id": release_id, "network_id": empty_net},
    )
    assert create.status_code == 400
    assert create.json()["code"] == "rollout_no_targets"


def test_preview_previous_release_and_active_rollout(
    client, user_headers, session_factory, monkeypatch, tmp_path
):
    admin = user_headers["admin"]
    releases = _register_releases(
        client,
        admin,
        monkeypatch,
        tmp_path,
        {
            "0.7.0": (("linux", "amd64"),),
            "0.8.0": (("linux", "amd64"),),
            "0.9.0": (("linux", "amd64"),),
        },
    )
    net = _setup_network(session_factory)
    _create_peer(session_factory, net, "peer-a", "10.50.0.2")

    target_id = releases["0.9.0"]["id"]
    resp = client.post(
        PREVIEW_URL, headers=admin, json={"release_id": target_id, "network_id": net}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["previous_release_id"] == releases["0.8.0"]["id"]
    assert body["previous_release_version"] == "0.8.0"
    assert body["active_rollout_id"] is None

    # Explicit previous_release_id.
    prev_id = releases["0.7.0"]["id"]
    resp = client.post(
        PREVIEW_URL,
        headers=admin,
        json={
            "release_id": target_id,
            "network_id": net,
            "previous_release_id": prev_id,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["previous_release_id"] == prev_id
    assert body["previous_release_version"] == "0.7.0"

    # Same target and previous release -> 400 invalid_previous_release.
    same_prev = client.post(
        PREVIEW_URL,
        headers=admin,
        json={"release_id": target_id, "previous_release_id": target_id},
    )
    assert same_prev.status_code == 400
    assert same_prev.json()["code"] == "invalid_previous_release"

    # Start a real rollout: preview reports active_rollout_id with HTTP 200.
    create = client.post(
        "/api/v1/updates/rollouts",
        headers=admin,
        json={"release_id": target_id, "network_id": net, "canary_percent": 50},
    )
    assert create.status_code == 201, create.text
    rollout_id = create.json()["id"]

    resp = client.post(PREVIEW_URL, headers=admin, json={"release_id": target_id})
    assert resp.status_code == 200, resp.text
    assert resp.json()["active_rollout_id"] == rollout_id

    # Paused rollout also counts as active/paused.
    pause = client.post(
        f"/api/v1/updates/rollouts/{rollout_id}/pause", headers=admin
    )
    assert pause.status_code == 200
    resp = client.post(PREVIEW_URL, headers=admin, json={"release_id": target_id})
    assert resp.status_code == 200
    assert resp.json()["active_rollout_id"] == rollout_id


def test_preview_validation_errors_and_no_side_effects(
    client, user_headers, session_factory, monkeypatch, tmp_path
):
    admin = user_headers["admin"]
    releases = _register_releases(
        client, admin, monkeypatch, tmp_path, {"0.9.0": (("linux", "amd64"),)}
    )
    release_id = releases["0.9.0"]["id"]
    net1 = _setup_network(session_factory, "net-one", "10.50.0.0/16")
    net2 = _setup_network(session_factory, "net-two", "10.60.0.0/16")
    peer1 = _create_peer(session_factory, net1, "peer1", "10.50.0.2")
    group2 = _create_group(session_factory, net2, "other-group", [])

    before = _row_counts(session_factory)

    # Valid preview creates no rows and writes no audit events.
    ok = client.post(PREVIEW_URL, headers=admin, json={"release_id": release_id})
    assert ok.status_code == 200
    assert ok.json()["candidate_count"] == 1
    assert ok.json()["candidates"][0]["peer_id"] == peer1
    assert _row_counts(session_factory) == before

    # Group from another network -> 400 group_network_mismatch (preview and create agree).
    mismatch_payload = {
        "release_id": release_id,
        "network_id": net1,
        "group_id": group2,
    }
    mismatch = client.post(PREVIEW_URL, headers=admin, json=mismatch_payload)
    assert mismatch.status_code == 400
    assert mismatch.json()["code"] == "group_network_mismatch"
    create_mismatch = client.post(
        "/api/v1/updates/rollouts", headers=admin, json=mismatch_payload
    )
    assert create_mismatch.status_code == 400
    assert create_mismatch.json()["code"] == mismatch.json()["code"]

    cases = [
        ({"release_id": 999999}, 404, "release_not_found"),
        ({"release_id": release_id, "network_id": 999999}, 404, "network_not_found"),
        ({"release_id": release_id, "group_id": 999999}, 404, "group_not_found"),
        ({"release_id": release_id, "canary_percent": 0}, 422, "validation_error"),
        ({"release_id": release_id, "canary_percent": 101}, 422, "validation_error"),
    ]
    for payload, expected_status, expected_code in cases:
        resp = client.post(PREVIEW_URL, headers=admin, json=payload)
        assert resp.status_code == expected_status, resp.text
        assert resp.json()["code"] == expected_code

    assert _row_counts(session_factory) == before
