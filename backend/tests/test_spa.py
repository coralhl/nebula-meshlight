"""Tests for serving the built SPA from FastAPI."""

from pathlib import Path

import pytest

DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"

pytestmark = pytest.mark.skipif(
    not (DIST / "index.html").exists(), reason="web UI is not built"
)


def test_spa_served_on_unknown_non_api_path(client):
    resp = client.get("/peers")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]
    assert "Nebula Meshlight" in resp.text


def test_unknown_api_path_is_json_404(client):
    resp = client.get("/api/v1/does-not-exist")
    assert resp.status_code == 404
    assert resp.json()["code"] == "not_found"


def test_static_asset_served(client):
    assets = sorted((DIST / "assets").glob("*.js"))
    assert assets, "no built JS assets found"
    resp = client.get(f"/assets/{assets[0].name}")
    assert resp.status_code == 200
    assert "javascript" in resp.headers["content-type"]
