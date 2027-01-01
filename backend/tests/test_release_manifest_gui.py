"""Tests for schema 2 release manifests carrying signed GUI artifacts."""

import hashlib
import json

import pytest

from app.utils import release_manifest


def _entry(os_name: str, arch: str, filename: str, content: bytes) -> dict:
    return {
        "os": os_name,
        "arch": arch,
        "filename": filename,
        "sha256": hashlib.sha256(content).hexdigest(),
        "size": len(content),
    }


def _schema2_raw(artifacts: list[dict], gui_artifacts: list[dict]) -> str:
    return json.dumps(
        {
            "schema": 2,
            "version": "0.8.2",
            "published_at": "2026-12-31T00:00:00Z",
            "artifacts": artifacts,
            "gui_artifacts": gui_artifacts,
        },
        sort_keys=True,
        separators=(",", ":"),
    )


def test_parse_schema2_gui_artifacts():
    agent = _entry("linux", "amd64", "nebula-agent-linux-amd64", b"agent")
    gui_linux = _entry("linux", "amd64", "nebula-agent-gui-linux-amd64", b"gui-linux")
    gui_win = _entry("windows", "amd64", "nebula-agent-gui-windows-amd64.exe", b"gui-win")
    manifest = release_manifest.parse_manifest(
        _schema2_raw([agent], [gui_linux, gui_win])
    )
    assert manifest["schema"] == 2
    assert manifest["artifacts"] == [agent]
    assert manifest["gui_artifacts"] == [gui_linux, gui_win]
    assert release_manifest.artifact_for_platform(manifest, "linux", "amd64") == agent
    assert (
        release_manifest.gui_artifact_for_platform(manifest, "windows", "amd64")
        == gui_win
    )
    assert release_manifest.gui_artifact_for_platform(manifest, "linux", "arm64") is None


def test_schema2_rejects_duplicate_filenames_and_platforms():
    agent = _entry("linux", "amd64", "nebula-agent-linux-amd64", b"agent")
    gui = _entry("linux", "amd64", "nebula-agent-gui-linux-amd64", b"gui")
    duplicate_name = _entry("windows", "amd64", "nebula-agent-linux-amd64", b"other")
    with pytest.raises(release_manifest.ManifestError, match="duplicate artifact filename"):
        release_manifest.parse_manifest(_schema2_raw([agent], [duplicate_name]))
    duplicate_platform = _entry("linux", "amd64", "nebula-agent-gui-other", b"gui2")
    with pytest.raises(release_manifest.ManifestError, match="duplicate gui_artifacts platform"):
        release_manifest.parse_manifest(_schema2_raw([agent], [gui, duplicate_platform]))


def test_verify_release_files_checks_gui_artifacts(tmp_path, monkeypatch):
    monkeypatch.setenv("NML_RELEASES_DIR", str(tmp_path))
    release_dir = tmp_path / "0.8.2"
    release_dir.mkdir()
    agent_content = b"agent"
    gui_content = b"gui-linux"
    agent = _entry("linux", "amd64", "nebula-agent-linux-amd64", agent_content)
    gui = _entry("linux", "amd64", "nebula-agent-gui-linux-amd64", gui_content)
    (release_dir / agent["filename"]).write_bytes(agent_content)
    (release_dir / gui["filename"]).write_bytes(gui_content)
    manifest = release_manifest.parse_manifest(_schema2_raw([agent], [gui]))
    release_manifest.verify_release_files(manifest)

    (release_dir / gui["filename"]).write_bytes(b"corrupted-content")
    with pytest.raises(release_manifest.ManifestError, match="size mismatch"):
        release_manifest.verify_release_files(manifest)
    (release_dir / gui["filename"]).write_bytes(b"corrupted")
    with pytest.raises(release_manifest.ManifestError, match="sha256 mismatch"):
        release_manifest.verify_release_files(manifest)
    (release_dir / gui["filename"]).write_bytes(gui_content)
    (release_dir / gui["filename"]).unlink()
    with pytest.raises(release_manifest.ManifestError, match="missing"):
        release_manifest.verify_release_files(manifest)
