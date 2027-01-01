"""Tests for API tokens used by MCP/automation clients."""

from datetime import datetime, timedelta, timezone

from app import models
from app.utils.security import create_access_token
from app.utils.tokens import hash_token


def _step_up_headers(user_id: int) -> dict[str, str]:
    return {
        "Authorization": "Bearer " + create_access_token({"sub": str(user_id)}),
        "X-Step-Up-Token": create_access_token(
            {"sub": str(user_id), "purpose": "step_up"}
        ),
    }


def test_api_token_create_use_revoke_and_audit(
    client, user_headers, session_factory
):
    admin = user_headers["admin"]
    step_up = {k: v for k, v in admin.items() if k != "X-Step-Up-Token"}
    denied = client.post(
        "/api/v1/api-tokens",
        json={"name": "mcp-test"},
        headers=step_up,
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "step_up_required"

    created = client.post(
        "/api/v1/api-tokens",
        json={"name": "mcp-test", "expires_in_days": 30},
        headers=admin,
    )
    assert created.status_code == 201, created.text
    body = created.json()
    token = body["token"]
    assert token.startswith("nml_pat_")
    assert body["name"] == "mcp-test"
    assert body["revoked_at"] is None
    token_id = body["id"]

    with session_factory() as session:
        row = session.get(models.ApiToken, token_id)
        assert row.token_hash == hash_token(token)
        assert row.token_hash != token
        assert row.last_used_at is None

    listed = client.get("/api/v1/api-tokens", headers=admin)
    assert listed.status_code == 200
    assert listed.json()[0]["name"] == "mcp-test"
    assert all("token" not in item for item in listed.json())

    api_headers = {"Authorization": f"Bearer {token}"}
    me = client.get("/api/v1/auth/me", headers=api_headers)
    assert me.status_code == 200, me.text
    assert me.json()["username"] == "admin"
    with session_factory() as session:
        assert session.get(models.ApiToken, token_id).last_used_at is not None

    # API token inherits system_admin role; MCP source is recorded in audit.
    networks = client.get(
        "/api/v1/networks",
        headers={**api_headers, "X-NML-Source": "mcp"},
    )
    assert networks.status_code == 200
    settings_update = client.patch(
        "/api/v1/settings",
        json={"external_url": "https://mcp.example.com"},
        headers={**api_headers, "X-NML-Source": "mcp"},
    )
    assert settings_update.status_code == 200, settings_update.text
    with session_factory() as session:
        event = (
            session.query(models.AuditEvent)
            .filter_by(action="api_token.create")
            .one()
        )
        assert event.details["name"] == "mcp-test"
        assert token not in str(event.details)
        mcp_event = (
            session.query(models.AuditEvent)
            .filter_by(action="settings.update")
            .one()
        )
        assert mcp_event.details["source"] == "mcp"

    revoked = client.delete(f"/api/v1/api-tokens/{token_id}", headers=admin)
    assert revoked.status_code == 204
    assert client.get("/api/v1/auth/me", headers=api_headers).status_code == 401
    assert client.delete(
        f"/api/v1/api-tokens/{token_id}", headers=step_up
    ).status_code == 403
    assert client.delete(
        f"/api/v1/api-tokens/{token_id}/permanent", headers=step_up
    ).status_code == 403
    with session_factory() as session:
        assert session.get(models.ApiToken, token_id) is not None
    deleted = client.delete(
        f"/api/v1/api-tokens/{token_id}/permanent", headers=admin
    )
    assert deleted.status_code == 204
    with session_factory() as session:
        assert session.get(models.ApiToken, token_id) is None
        event = (
            session.query(models.AuditEvent)
            .filter_by(action="api_token.delete")
            .one()
        )
        assert event.details["name"] == "mcp-test"
    assert all(item["id"] != token_id for item in client.get("/api/v1/api-tokens", headers=admin).json())


def test_api_token_role_scope_expiry_and_ownership(
    client, user_headers, session_factory
):
    step_up_admin = _step_up_headers(1)
    viewer = (
        client.get("/api/v1/auth/me", headers={"Authorization": "Bearer " + create_access_token({"sub": "2"})})
    )
    assert viewer.status_code == 200

    # Viewer token cannot use system-admin endpoints but can read own /me.
    viewer_headers = _step_up_headers(2)
    created = client.post(
        "/api/v1/api-tokens",
        json={"name": "viewer-token", "expires_in_days": 7},
        headers=viewer_headers,
    )
    assert created.status_code == 201, created.text
    viewer_token = created.json()["token"]
    viewer_api = {"Authorization": f"Bearer {viewer_token}"}
    assert client.get("/api/v1/auth/me", headers=viewer_api).status_code == 200
    assert client.get("/api/v1/cas", headers=viewer_api).status_code == 403

    # Viewer cannot revoke admin's token; admin can revoke own.
    admin_created = client.post(
        "/api/v1/api-tokens",
        json={"name": "admin-token"},
        headers=step_up_admin,
    )
    assert admin_created.status_code == 201
    admin_token_id = admin_created.json()["id"]
    assert client.delete(
        f"/api/v1/api-tokens/{admin_token_id}", headers=viewer_headers
    ).status_code == 404

    # Expired token is rejected.
    with session_factory() as session:
        session.add(models.ApiToken(
            user_id=1,
            name="expired",
            token_hash=hash_token("nml_pat_expired"),
            expires_at=datetime.now(timezone.utc) - timedelta(days=1),
        ))
        session.commit()
    assert client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer nml_pat_expired"},
    ).status_code == 401
    assert client.get("/api/v1/api-tokens", headers=viewer_headers).status_code == 200
    assert client.delete(
        f"/api/v1/api-tokens/{admin_token_id}/permanent", headers=viewer_headers
    ).status_code == 404
