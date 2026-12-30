"""Tests for peer installation endpoints."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_install_script_public(client):
    resp = client.get("/install.sh")
    assert resp.status_code == 200
    assert "text/x-shellscript" in resp.headers["content-type"]
    assert "--setup-key" in resp.text
    assert "systemctl enable --now nebula-agent" in resp.text
    assert "Downloads/binaries" not in resp.text


def test_downloads_whitelist(client):
    script = client.get("/update-agent.sh")
    assert script.status_code == 200
    assert "--download-base" in script.text
    assert "nebula-agent" in script.text
    unknown = client.get("/downloads/not-a-file")
    assert unknown.status_code == 404
    unit = client.get("/downloads/nebula.service")
    assert unit.status_code == 200
    assert "ExecStart" in unit.text
    if (ROOT / "bin" / "nebula-agent").exists():
        binary = client.get("/downloads/nebula-agent")
        assert binary.status_code == 200
        assert len(binary.content) > 100000
