"""Tests for listing and downloading signed releases from GitHub."""

import base64
import hashlib
import json
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app import models
from app.crud import github_releases


class FakeResponse:
    def __init__(self, url: str, data: bytes):
        self.url = url
        self._data = data
        self._offset = 0

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            chunk = self._data[self._offset :]
            self._offset = len(self._data)
            return chunk
        chunk = self._data[self._offset : self._offset + size]
        self._offset += len(chunk)
        return chunk

    def geturl(self) -> str:
        return self.url

    def close(self) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args) -> None:
        pass


def _keypair():
    private = Ed25519PrivateKey.generate()
    public = private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    return private, base64.b64encode(public).decode()


def _make_release(version: str, private, include_zip: bool = True):
    assets = []
    files: dict[str, bytes] = {}
    artifacts = []
    for os_name, arch, ext in (
        ("linux", "amd64", ""),
        ("linux", "arm64", ""),
        ("windows", "amd64", ".exe"),
    ):
        filename = f"nebula-agent-{os_name}-{arch}{ext}"
        content = f"agent-{version}-{os_name}-{arch}".encode() * 32
        files[filename] = content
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
        "published_at": "2026-12-31T00:00:00Z",
        "artifacts": artifacts,
    }
    raw = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    signature = base64.b64encode(private.sign(raw)).decode()
    files[github_releases.MANIFEST_FILENAME] = raw
    files[github_releases.SIGNATURE_FILENAME] = (signature + "\n").encode()
    if include_zip:
        files[github_releases.WINDOWS_BUNDLE_FILENAME] = b"zip-bundle-bytes"
    tag = f"v{version}"
    base = f"https://github.com/coralhl/nebula-meshlight/releases/download/{tag}/"
    for name, content in files.items():
        assets.append(
            {
                "name": name,
                "size": len(content),
                "browser_download_url": base + name,
            }
        )
    release_json = {
        "tag_name": tag,
        "name": f"Nebula Meshlight {tag}",
        "published_at": "2026-12-31T00:00:00Z",
        "draft": False,
        "prerelease": False,
        "assets": assets,
    }
    return release_json, files, raw, signature


def _fake_urlopen_factory(releases: list[dict], files_by_url: dict[str, bytes], calls: list[str]):
    def fake_urlopen(request, timeout=None):
        url = request.full_url if hasattr(request, "full_url") else request
        calls.append(url)
        if url == "https://api.github.com/repos/coralhl/nebula-meshlight/releases?per_page=30":
            return FakeResponse(url, json.dumps(releases).encode())
        for release in releases:
            tag = release["tag_name"]
            if url == f"https://api.github.com/repos/coralhl/nebula-meshlight/releases/tags/{tag}":
                return FakeResponse(url, json.dumps(release).encode())
        if url in files_by_url:
            return FakeResponse(url, files_by_url[url])
        raise AssertionError(f"unexpected URL: {url}")

    return fake_urlopen


def test_list_and_download_github_release(
    client, user_headers, session_factory, monkeypatch, tmp_path
):
    private, public_b64 = _keypair()
    monkeypatch.setenv("NML_RELEASES_DIR", str(tmp_path))
    monkeypatch.setenv("NML_RELEASE_PUBLIC_KEY", public_b64)
    release_json, files, raw, signature = _make_release("0.9.0", private)
    older_json = {
        "tag_name": "v0.4.0",
        "name": "Old",
        "published_at": "2026-12-01T00:00:00Z",
        "draft": False,
        "prerelease": False,
        "assets": [],
    }
    files_by_url = {
        asset["browser_download_url"]: files[asset["name"]]
        for asset in release_json["assets"]
    }
    calls: list[str] = []
    monkeypatch.setattr(
        github_releases.urllib.request,
        "urlopen",
        _fake_urlopen_factory([release_json, older_json], files_by_url, calls),
    )

    admin = user_headers["admin"]
    unauth = client.get("/api/v1/updates/github/releases")
    assert unauth.status_code == 401
    viewer = client.get("/api/v1/updates/github/releases", headers=user_headers["user"])
    assert viewer.status_code == 403

    listed = client.get("/api/v1/updates/github/releases", headers=admin)
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert [item["tag"] for item in body] == ["v0.9.0", "v0.4.0"]
    assert body[0]["downloadable"] is True
    assert body[0]["downloaded"] is False
    assert body[0]["registered"] is False
    assert github_releases.WINDOWS_BUNDLE_FILENAME in body[0]["assets"]
    assert body[1]["downloadable"] is False

    no_step_up = {k: v for k, v in admin.items() if k != "X-Step-Up-Token"}
    denied = client.post("/api/v1/updates/github/releases/v0.9.0/download", headers=no_step_up)
    assert denied.status_code == 403

    downloaded = client.post(
        "/api/v1/updates/github/releases/v0.9.0/download", headers=admin
    )
    assert downloaded.status_code == 200, downloaded.text
    result = downloaded.json()
    assert result["version"] == "0.9.0"
    assert result["manifest_sha256"] == hashlib.sha256(raw).hexdigest()
    assert [a["os"] + "/" + a["arch"] for a in result["artifacts"]] == [
        "linux/amd64",
        "linux/arm64",
        "windows/amd64",
    ]

    version_dir = tmp_path / "0.9.0"
    assert (version_dir / "manifest.json").read_bytes() == raw
    assert (version_dir / "manifest.json.signature").read_text().strip() == signature
    for asset in release_json["assets"]:
        assert (version_dir / asset["name"]).read_bytes() == files[asset["name"]]

    with session_factory() as session:
        assert session.query(models.AgentRelease).filter_by(version="0.9.0").count() == 1
        audit = (
            session.query(models.AuditEvent)
            .filter(models.AuditEvent.action == "agent_release.download")
            .all()
        )
        assert len(audit) == 1
        assert audit[0].details["version"] == "0.9.0"

    listed_again = client.get("/api/v1/updates/github/releases", headers=admin)
    assert listed_again.status_code == 200
    first = listed_again.json()[0]
    assert first["downloaded"] is True
    assert first["registered"] is True

    # Repeating the download with identical content returns the existing release.
    calls.clear()
    repeated = client.post(
        "/api/v1/updates/github/releases/v0.9.0/download", headers=admin
    )
    assert repeated.status_code == 200, repeated.text
    assert repeated.json()["id"] == result["id"]
    # An existing valid version is registered without re-downloading binaries.
    assert not any(
        "nebula-agent-" in url or github_releases.WINDOWS_BUNDLE_FILENAME in url
        for url in calls
    )


def test_download_rejects_tampered_asset_and_invalid_tag(
    client, user_headers, session_factory, monkeypatch, tmp_path
):
    private, public_b64 = _keypair()
    monkeypatch.setenv("NML_RELEASES_DIR", str(tmp_path))
    monkeypatch.setenv("NML_RELEASE_PUBLIC_KEY", public_b64)
    release_json, files, _raw, _signature = _make_release("0.9.0", private)
    files_by_url = {
        asset["browser_download_url"]: files[asset["name"]]
        for asset in release_json["assets"]
    }
    first_asset = next(
        asset for asset in release_json["assets"] if asset["name"].startswith("nebula-agent-")
    )
    tampered = bytearray(files[first_asset["name"]])
    tampered[0] ^= 0xFF
    files_by_url[first_asset["browser_download_url"]] = bytes(tampered)
    calls: list[str] = []
    monkeypatch.setattr(
        github_releases.urllib.request,
        "urlopen",
        _fake_urlopen_factory([release_json], files_by_url, calls),
    )

    admin = user_headers["admin"]
    invalid = client.post(
        "/api/v1/updates/github/releases/not-a-tag/download", headers=admin
    )
    assert invalid.status_code == 400
    assert invalid.json()["code"] == "invalid_release_tag"
    assert calls == []

    mismatch = client.post(
        "/api/v1/updates/github/releases/v0.9.0/download", headers=admin
    )
    assert mismatch.status_code == 400
    assert mismatch.json()["code"] == "github_asset_mismatch"
    assert not (tmp_path / "0.9.0").exists()
    assert [p.name for p in tmp_path.iterdir()] == []
    with session_factory() as session:
        assert session.query(models.AgentRelease).count() == 0


def test_download_missing_asset_and_existing_directory_conflict(
    client, user_headers, monkeypatch, tmp_path
):
    private, public_b64 = _keypair()
    monkeypatch.setenv("NML_RELEASES_DIR", str(tmp_path))
    monkeypatch.setenv("NML_RELEASE_PUBLIC_KEY", public_b64)
    release_json, files, _raw, _signature = _make_release("0.9.0", private)
    release_json["assets"] = [
        asset
        for asset in release_json["assets"]
        if asset["name"] != "nebula-agent-linux-arm64"
    ]
    files_by_url = {
        asset["browser_download_url"]: files[asset["name"]]
        for asset in release_json["assets"]
    }
    calls: list[str] = []
    monkeypatch.setattr(
        github_releases.urllib.request,
        "urlopen",
        _fake_urlopen_factory([release_json], files_by_url, calls),
    )
    admin = user_headers["admin"]
    missing = client.post(
        "/api/v1/updates/github/releases/v0.9.0/download", headers=admin
    )
    assert missing.status_code == 400
    assert missing.json()["code"] == "github_asset_missing"
    assert "nebula-agent-linux-arm64" in missing.json()["detail"]

    # Now restore the asset list, but occupy the target directory with foreign files.
    release_json, files, _raw, _signature = _make_release("0.9.0", private)
    files_by_url = {
        asset["browser_download_url"]: files[asset["name"]]
        for asset in release_json["assets"]
    }
    calls.clear()
    monkeypatch.setattr(
        github_releases.urllib.request,
        "urlopen",
        _fake_urlopen_factory([release_json], files_by_url, calls),
    )
    target = tmp_path / "0.9.0"
    target.mkdir()
    (target / "foreign.txt").write_text("keep")
    conflict = client.post(
        "/api/v1/updates/github/releases/v0.9.0/download", headers=admin
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "release_dir_conflict"
    assert (target / "foreign.txt").read_text() == "keep"


def test_asset_url_validation():
    # Sanity-check URL guards directly without network access.
    for url in (
        "http://github.com/coralhl/nebula-meshlight/releases/download/v0.9.0/x",
        "https://evil.example/coralhl/nebula-meshlight/releases/download/v0.9.0/x",
        "https://github.com/other/repo/releases/download/v0.9.0/x",
    ):
        try:
            github_releases._validate_asset_url(url)
        except Exception as exc:  # noqa: BLE001
            assert getattr(exc, "code", None) == "github_asset_url_invalid"
        else:
            raise AssertionError(f"accepted URL: {url}")
    valid = "https://github.com/coralhl/nebula-meshlight/releases/download/v0.9.0/nebula-agent-linux-amd64"
    github_releases._validate_asset_url(valid)
    assert urlsplit(valid).hostname == "github.com"
