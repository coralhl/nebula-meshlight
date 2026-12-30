"""Tests for API audit log."""

from app import models


def _create_ca(session_factory):
    with session_factory() as session:
        ca = models.CA(
            name="corp-ca",
            crt="ca-crt",
            key_encrypted="enc:v1:stub",
            fingerprint="fp",
        )
        session.add(ca)
        session.commit()
        return ca.id


def test_audit_log_records_actions_without_secrets(
    client, user_headers, session_factory
):
    headers = user_headers["admin"]
    ca_id = _create_ca(session_factory)
    network = client.post(
        "/api/v1/networks",
        json={
            "name": "office",
            "cidr": "10.50.0.0/16",
            "ca_id": ca_id,
            "dns_domain": "office.nebula",
        },
        headers=headers,
    )
    assert network.status_code == 201
    network_id = network.json()["id"]

    group = client.post(
        f"/api/v1/networks/{network_id}/groups",
        json={"name": "servers"},
        headers=headers,
    )
    assert group.status_code == 201
    group_id = group.json()["id"]

    key_resp = client.post(
        f"/api/v1/networks/{network_id}/setup-keys",
        json={"name": "laptops"},
        headers=headers,
    )
    assert key_resp.status_code == 201
    raw_key = key_resp.json()["key"]

    settings = client.patch(
        "/api/v1/settings",
        json={"external_url": "https://neb.example.com/"},
        headers=headers,
    )
    assert settings.status_code == 200

    events_resp = client.get(
        f"/api/v1/audit-events?network_id={network_id}&limit=100",
        headers=headers,
    )
    assert events_resp.status_code == 200
    events = events_resp.json()["items"]
    actions = [event["action"] for event in events]
    assert "network.create" in actions
    assert "group.create" in actions
    assert "setup_key.create" in actions

    group_event = next(e for e in events if e["action"] == "group.create")
    assert group_event["username"] == "admin"
    assert group_event["object_id"] == group_id
    assert group_event["network_id"] == network_id
    assert group_event["details"] == {"name": "servers"}

    key_event = next(e for e in events if e["action"] == "setup_key.create")
    assert key_event["details"]["name"] == "laptops"
    assert raw_key not in str(key_event)

    settings_resp = client.get(
        "/api/v1/audit-events?action=settings.update", headers=headers
    )
    assert settings_resp.status_code == 200
    settings_events = settings_resp.json()["items"]
    assert settings_events
    assert settings_events[0]["details"] == {"fields": ["external_url"]}
    assert "neb.example.com" not in str(settings_events[0])

    filtered = client.get(
        "/api/v1/audit-events?action=group.create", headers=headers
    )
    assert filtered.status_code == 200
    assert all(e["action"] == "group.create" for e in filtered.json()["items"])

    forbidden = client.get("/api/v1/audit-events", headers=user_headers["user"])
    assert forbidden.status_code == 403


def test_audit_sanitize_drops_sensitive_keys():
    from app.crud.audit import _sanitize

    cleaned = _sanitize(
        {
            "name": "peer1",
            "password": "secret",
            "secret_key": "secret",
            "agent_token": "token",
            "private_key": "key",
            "certificate": "cert",
            "nested": {"setup_key": "nbsk_123", "ok": True},
        }
    )
    assert cleaned == {"name": "peer1", "nested": {"ok": True}}
