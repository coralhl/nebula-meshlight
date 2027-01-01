"""Tests for signed agent releases and staged rollouts."""

import base64
import hashlib
import json

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app import models
from app.utils.tokens import hash_token

STATE_HASH = "sha256:" + "a" * 64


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


def _setup_network(session_factory):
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


def _heartbeat(client, token, *, version="0.8.0", status="ok", last_error=None):
    return client.post(
        "/api/agent/v1/heartbeat",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "applied_state_version": 1,
            "applied_state_hash": STATE_HASH,
            "agent_version": version,
            "hostname": "host",
            "status": status,
            "last_error": last_error,
        },
    )


def test_release_scan_agent_update_and_artifact_download(
    client, user_headers, session_factory, monkeypatch, tmp_path
):
    private, public_b64 = _keypair()
    monkeypatch.setenv("NML_RELEASES_DIR", str(tmp_path))
    monkeypatch.setenv("NML_RELEASE_PUBLIC_KEY", public_b64)
    raw, _signature, artifacts = _write_release(tmp_path, "0.8.0", private)
    bad_dir = tmp_path / "0.9.0"
    bad_dir.mkdir()
    (bad_dir / "manifest.json").write_text(raw.replace("0.8.0", "0.9.0"))
    (bad_dir / "manifest.json.signature").write_text(base64.b64encode(b"x" * 64).decode())

    admin = user_headers["admin"]
    no_step_up = {k: v for k, v in admin.items() if k != "X-Step-Up-Token"}
    denied = client.post("/api/v1/updates/releases/scan", headers=no_step_up)
    assert denied.status_code == 403

    resp = client.post("/api/v1/updates/releases/scan", headers=admin)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert [item["version"] for item in body["releases"]] == ["0.8.0"]
    assert body["releases"][0]["artifacts"][0]["os"] == "linux"
    assert len(body["errors"]) == 1 and "0.9.0" in body["errors"][0]

    network_id = _setup_network(session_factory)
    _create_peer(
        session_factory, network_id, "laptop", "10.50.0.2", token="nbat_release_test"
    )
    update = client.get(
        "/api/agent/v1/updates",
        headers={"Authorization": "Bearer nbat_release_test"},
    )
    assert update.status_code == 200, update.text
    info = update.json()
    assert info["version"] == "0.8.0"
    assert info["manifest"] == raw
    assert info["manifest_signature"]
    assert info["sha256"] == artifacts[0]["sha256"]
    download = client.get(info["download_url"])
    assert download.status_code == 200
    assert download.content == b"agent-binary-0.8.0-linux-amd64"

    # Direct registration requires a valid signature and rejects duplicates.
    releases = client.get("/api/v1/updates/releases", headers=admin)
    assert releases.status_code == 200
    assert len(releases.json()) == 1
    duplicate = client.post(
        "/api/v1/updates/releases",
        headers=admin,
        json={"manifest": raw, "signature": info["manifest_signature"]},
    )
    assert duplicate.status_code == 201
    invalid = client.post(
        "/api/v1/updates/releases",
        headers=admin,
        json={"manifest": raw.replace("0.8.0", "0.8.1"), "signature": info["manifest_signature"]},
    )
    assert invalid.status_code == 400


def test_rollout_canary_pause_resume_and_rollback(
    client, user_headers, session_factory, monkeypatch, tmp_path
):
    private, public_b64 = _keypair()
    monkeypatch.setenv("NML_RELEASES_DIR", str(tmp_path))
    monkeypatch.setenv("NML_RELEASE_PUBLIC_KEY", public_b64)
    for version in ("0.8.0", "0.9.0"):
        _write_release(tmp_path, version, private)
    admin = user_headers["admin"]
    scan = client.post("/api/v1/updates/releases/scan", headers=admin)
    assert scan.status_code == 200
    releases = {item["version"]: item for item in scan.json()["releases"]}

    network_id = _setup_network(session_factory)
    _create_peer(session_factory, network_id, "a", "10.50.0.2", token="nbat_a")
    _create_peer(session_factory, network_id, "b", "10.50.0.3", token="nbat_b")
    _create_peer(
        session_factory,
        network_id,
        "win",
        "10.50.0.4",
        os_name="windows",
        token="nbat_win",
    )

    create = client.post(
        "/api/v1/updates/rollouts",
        headers=admin,
        json={
            "release_id": releases["0.9.0"]["id"],
            "network_id": network_id,
            "canary_percent": 50,
        },
    )
    assert create.status_code == 201, create.text
    rollout = create.json()
    assert rollout["status"] == "active"
    assert rollout["progress"]["total"] == 1
    assert rollout["targets"][0]["peer_name"] in ("a", "b")
    duplicate = client.post(
        "/api/v1/updates/rollouts",
        headers=admin,
        json={"release_id": releases["0.9.0"]["id"], "network_id": network_id},
    )
    assert duplicate.status_code == 409

    target = rollout["targets"][0]
    target_token = "nbat_a" if target["peer_name"] == "a" else "nbat_b"
    other_token = "nbat_b" if target["peer_name"] == "a" else "nbat_a"
    assert client.get(
        "/api/agent/v1/updates",
        headers={"Authorization": f"Bearer {target_token}"},
    ).json()["version"] == "0.9.0"
    # Non-targeted peer also sees the latest release manually, but not via heartbeat.
    other_hb = _heartbeat(client, other_token)
    assert other_hb.status_code == 200
    assert other_hb.json()["agent_update"] is None
    target_hb = _heartbeat(client, target_token)
    assert target_hb.status_code == 200
    assert target_hb.json()["agent_update"]["version"] == "0.9.0"

    # Unrelated error on the old version before update must not pause rollout.
    unrelated_hb = _heartbeat(
        client, target_token, version="0.8.0", status="degraded", last_error="dns reconcile failed"
    )
    assert unrelated_hb.status_code == 200
    assert unrelated_hb.json()["agent_update"] is not None
    active_rollouts = client.get("/api/v1/updates/rollouts", headers=admin).json()
    assert active_rollouts[0]["status"] == "active"
    assert active_rollouts[0]["targets"][0]["state"] == "pending"

    failed_hb = _heartbeat(
        client,
        target_token,
        status="degraded",
        last_error="agent update failed: signature mismatch",
    )
    assert failed_hb.status_code == 200
    assert failed_hb.json()["agent_update"] is None
    rollouts = client.get("/api/v1/updates/rollouts", headers=admin).json()
    paused = rollouts[0]
    assert paused["status"] == "paused"
    assert "auto-pause" in paused["pause_reason"]
    assert paused["targets"][0]["state"] == "failed"
    assert "signature mismatch" in paused["targets"][0]["last_error"]

    resumed = client.post(
        f"/api/v1/updates/rollouts/{rollout['id']}/resume", headers=admin
    )
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "active"
    paused_again = client.post(
        f"/api/v1/updates/rollouts/{rollout['id']}/pause", headers=admin
    )
    assert paused_again.status_code == 200
    assert paused_again.json()["pause_reason"] == "manual"

    rollback = client.post(
        f"/api/v1/updates/rollouts/{rollout['id']}/rollback", headers=admin
    )
    assert rollback.status_code == 200, rollback.text
    rolled = rollback.json()
    assert rolled["release_version"] == "0.8.0"
    assert rolled["canary_percent"] == 100
    rollouts = client.get("/api/v1/updates/rollouts", headers=admin).json()
    old = next(item for item in rollouts if item["id"] == rollout["id"])
    assert old["status"] == "rolled_back"


def test_rollout_completes_when_target_reports_target_version(
    client, user_headers, session_factory, monkeypatch, tmp_path
):
    private, public_b64 = _keypair()
    monkeypatch.setenv("NML_RELEASES_DIR", str(tmp_path))
    monkeypatch.setenv("NML_RELEASE_PUBLIC_KEY", public_b64)
    _write_release(tmp_path, "0.8.0", private)
    _write_release(tmp_path, "0.9.0", private)
    admin = user_headers["admin"]
    releases = {
        item["version"]: item
        for item in client.post(
            "/api/v1/updates/releases/scan", headers=admin
        ).json()["releases"]
    }
    network_id = _setup_network(session_factory)
    _create_peer(session_factory, network_id, "only", "10.50.0.2", token="nbat_only")
    created = client.post(
        "/api/v1/updates/rollouts",
        headers=admin,
        json={
            "release_id": releases["0.9.0"]["id"],
            "network_id": network_id,
            "canary_percent": 100,
        },
    )
    assert created.status_code == 201, created.text
    rollout_id = created.json()["id"]
    hb = _heartbeat(client, "nbat_only", version="0.9.0", status="ok")
    assert hb.status_code == 200
    assert hb.json()["agent_update"] is None
    rollouts = client.get("/api/v1/updates/rollouts", headers=admin).json()
    done = next(item for item in rollouts if item["id"] == rollout_id)
    assert done["status"] == "completed"
    assert done["progress"] == {"total": 1, "pending": 0, "updated": 1, "failed": 0}


def test_release_purge_removes_files_and_checks_active_rollout(
    client, user_headers, session_factory, monkeypatch, tmp_path
):
    private, public_b64 = _keypair()
    monkeypatch.setenv("NML_RELEASES_DIR", str(tmp_path))
    monkeypatch.setenv("NML_RELEASE_PUBLIC_KEY", public_b64)
    for version in ("0.8.0", "0.9.0"):
        _write_release(tmp_path, version, private)
    admin = user_headers["admin"]
    no_step_up = {k: v for k, v in admin.items() if k != "X-Step-Up-Token"}
    scan = client.post("/api/v1/updates/releases/scan", headers=admin)
    assert scan.status_code == 200
    releases = {item["version"]: item for item in scan.json()["releases"]}

    # An active rollout still needs the release files.
    network_id = _setup_network(session_factory)
    _create_peer(session_factory, network_id, "a", "10.50.0.2", token="nbat_a")
    active = client.post(
        "/api/v1/updates/rollouts",
        headers=admin,
        json={"release_id": releases["0.9.0"]["id"], "network_id": network_id},
    )
    assert active.status_code == 201
    denied = client.delete(
        f"/api/v1/updates/releases/{releases['0.9.0']['id']}", headers=admin
    )
    assert denied.status_code == 409
    assert denied.json()["code"] == "release_in_use"

    # A completed rollout keeps its history, but its downloaded files can be removed.
    with session_factory() as session:
        rollout = session.get(models.AgentRollout, active.json()["id"])
        rollout.status = "completed"
        session.commit()
    completed = client.post(
        "/api/v1/updates/rollouts",
        headers=admin,
        json={"release_id": releases["0.8.0"]["id"], "network_id": network_id},
    )
    assert completed.status_code == 201
    rollout_id = completed.json()["id"]
    with session_factory() as session:
        rollout = session.get(models.AgentRollout, rollout_id)
        rollout.status = "completed"
        session.commit()
    assert client.delete(
        f"/api/v1/updates/releases/{releases['0.8.0']['id']}", headers=no_step_up
    ).status_code == 403
    purge = client.delete(
        f"/api/v1/updates/releases/{releases['0.8.0']['id']}", headers=admin
    )
    assert purge.status_code == 204, purge.text
    assert not (tmp_path / "0.8.0").exists()
    assert (tmp_path / "0.9.0").exists()
    visible = client.get("/api/v1/updates/releases", headers=admin).json()
    assert [item["version"] for item in visible] == ["0.9.0"]
    rollouts = client.get("/api/v1/updates/rollouts", headers=admin).json()
    history = [item for item in rollouts if item["id"] == rollout_id]
    assert history and history[0]["release_version"] == "0.8.0"
