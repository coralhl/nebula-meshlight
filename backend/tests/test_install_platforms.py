"""Tests for platform-aware install metadata and release bundle downloads."""

import hashlib
import io
import json
import zipfile
from datetime import datetime, timezone

import pytest
from fastapi import HTTPException

from app import models
from app.routers import install as install_router
from app.utils import release_manifest

LEGACY_NAMES = [
    "nebula",
    "nebula-cert",
    "nebula-agent",
    "nebula.service",
    "nebula-agent.service",
]


def _artifact_entry(os_name: str, arch: str, filename: str, content: bytes) -> dict:
    return {
        "os": os_name,
        "arch": arch,
        "filename": filename,
        "sha256": hashlib.sha256(content).hexdigest(),
        "size": len(content),
    }


def _manifest_raw(version: str, artifacts: list[dict], published_at: str | None = "2026-12-31T00:00:00Z") -> str:
    return json.dumps(
        {
            "schema": 1,
            "version": version,
            "published_at": published_at,
            "artifacts": artifacts,
        },
        sort_keys=True,
        separators=(",", ":"),
    )


def _insert_release(session_factory, version: str, raw: str, created_at: datetime | None = None) -> int:
    with session_factory() as session:
        release = models.AgentRelease(
            version=version,
            manifest=raw,
            signature="sig",
            manifest_sha256=release_manifest.manifest_sha256(raw),
            created_at=created_at or datetime(2026, 12, 31, tzinfo=timezone.utc),
        )
        session.add(release)
        session.commit()
        return release.id


def test_install_platforms_legacy_bundle_availability(
    client, monkeypatch, tmp_path
):
    artifacts_map = {}
    for name in LEGACY_NAMES:
        path = tmp_path / name
        path.write_bytes(b"data")
        artifacts_map[name] = path
    monkeypatch.setattr(install_router, "ARTIFACTS", artifacts_map)

    artifacts_map["nebula-cert"].unlink()
    artifacts_map["nebula-agent.service"].unlink()
    resp = client.get("/install/platforms")
    assert resp.status_code == 200
    assert resp.headers["cache-control"] == "no-store"
    legacy = resp.json()["legacy_linux_amd64"]
    assert legacy["available"] is False
    assert legacy["missing"] == ["nebula-cert", "nebula-agent.service"]
    assert resp.json()["releases"] == []

    for name in LEGACY_NAMES:
        if not artifacts_map[name].exists():
            artifacts_map[name].write_bytes(b"data")
    # A directory with the expected name must not count as a binary file.
    artifacts_map["nebula"].unlink()
    artifacts_map["nebula"].mkdir()
    legacy = client.get("/install/platforms").json()["legacy_linux_amd64"]
    assert legacy == {"available": False, "missing": ["nebula"]}

    artifacts_map["nebula"].rmdir()
    artifacts_map["nebula"].write_bytes(b"data")
    legacy = client.get("/install/platforms").json()["legacy_linux_amd64"]
    assert legacy == {"available": True, "missing": []}


def test_install_platforms_lists_only_existing_manifest_artifacts(
    client, session_factory, user_headers, monkeypatch, tmp_path
):
    monkeypatch.setenv("NML_RELEASES_DIR", str(tmp_path))
    version = "0.8.0"
    release_dir = tmp_path / version
    release_dir.mkdir(parents=True)

    arm_content = b"arm64-agent-binary"
    win_content = b"windows-agent-binary"
    arm_name = "nebula-agent-linux-arm64"
    win_name = "nebula-agent-windows-amd64.exe"
    (release_dir / arm_name).write_bytes(arm_content)
    (release_dir / win_name).write_bytes(win_content)
    # Not listed in manifest: must never be advertised.
    (release_dir / "nebula-agent-darwin-arm64").write_bytes(b"unlisted")

    arm_entry = _artifact_entry("linux", "arm64", arm_name, arm_content)
    win_entry = _artifact_entry("windows", "amd64", win_name, win_content)
    missing_entry = _artifact_entry(
        "linux",
        "amd64",
        "nebula-agent-linux-amd64",
        b"not-on-disk",
    )
    # Manifest lists linux/amd64 before arm64 and windows so sorting is verified.
    raw = _manifest_raw(
        version,
        [win_entry, missing_entry, arm_entry],
        published_at="2026-12-30T12:00:00Z",
    )
    _insert_release(
        session_factory,
        version,
        raw,
        created_at=datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc),
    )
    # Older release with a broken manifest must be skipped without a 500.
    _insert_release(
        session_factory,
        "0.7.0",
        "{broken json",
        created_at=datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc),
    )

    resp = client.get("/install/platforms")
    assert resp.status_code == 200
    auth_resp = client.get("/install/platforms", headers=user_headers["user"])
    assert auth_resp.status_code == 200
    assert auth_resp.json() == resp.json()
    releases = resp.json()["releases"]
    assert [r["version"] for r in releases] == [version]
    entry = releases[0]
    assert entry["published_at"] == "2026-12-30T12:00:00Z"
    assert entry["windows_bundle"] is None
    assert entry["platforms"] == [
        {
            "os": "linux",
            "arch": "arm64",
            "filename": arm_name,
            "sha256": arm_entry["sha256"],
            "size": len(arm_content),
            "download_url": f"/downloads/releases/{version}/{arm_name}",
        },
        {
            "os": "windows",
            "arch": "amd64",
            "filename": win_name,
            "sha256": win_entry["sha256"],
            "size": len(win_content),
            "download_url": f"/downloads/releases/{version}/{win_name}",
        },
    ]

    download = client.get(entry["platforms"][0]["download_url"])
    assert download.status_code == 200
    assert download.content == arm_content


def test_windows_bundle_metadata_and_download(
    client, session_factory, monkeypatch, tmp_path
):
    monkeypatch.setenv("NML_RELEASES_DIR", str(tmp_path))
    version = "0.8.0"
    release_dir = tmp_path / version
    release_dir.mkdir(parents=True)
    agent_content = b"agent-binary"
    agent_name = "nebula-agent-linux-amd64"
    (release_dir / agent_name).write_bytes(agent_content)
    raw = _manifest_raw(
        version,
        [_artifact_entry("linux", "amd64", agent_name, agent_content)],
    )
    _insert_release(session_factory, version, raw)

    before = client.get("/install/platforms").json()
    assert before["releases"][0]["windows_bundle"] is None
    assert client.get(f"/downloads/windows-bundle/{version}").status_code == 404

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("install.ps1", "param()\n")
        archive.writestr("nebula-agent.exe", b"exe")
    zip_bytes = buffer.getvalue()
    zip_name = "nebula-meshlight-agent-windows-amd64.zip"
    (release_dir / zip_name).write_bytes(zip_bytes)

    after = client.get("/install/platforms").json()
    bundle = after["releases"][0]["windows_bundle"]
    assert bundle == {
        "available": True,
        "version": version,
        "download_url": f"/downloads/windows-bundle/{version}",
        "sha256": hashlib.sha256(zip_bytes).hexdigest(),
        "size": len(zip_bytes),
    }

    resp = client.get(bundle["download_url"])
    assert resp.status_code == 200
    assert resp.content == zip_bytes
    assert resp.headers["content-type"].startswith("application/zip")
    assert resp.headers["cache-control"] == "no-store"
    assert zip_name in resp.headers["content-disposition"]

    assert client.get("/downloads/windows-bundle/9.9.9").status_code == 404
    assert client.get("/downloads/windows-bundle/latest").status_code == 404
    assert client.get("/downloads/windows-bundle/0.8.0..").status_code == 404
    assert client.get("/downloads/windows-bundle/..%5c..%5cwindows").status_code == 404
    with pytest.raises(HTTPException) as exc_info:
        install_router.download_windows_bundle("../0.8.0")
    assert exc_info.value.status_code == 404


def test_install_scripts_keep_amd64_guard(client):
    script = client.get("/install.sh")
    assert script.status_code == 200
    assert "Only linux-amd64 binaries are available" in script.text
    update = client.get("/update-agent.sh")
    assert update.status_code == 200
    assert "Only linux-amd64 binaries are available" in update.text
