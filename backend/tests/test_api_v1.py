"""Contract tests for auth/me, CA and network endpoints."""

import base64
import hashlib
from datetime import datetime, timedelta, timezone

from app import models
from app.utils.nebula import NebulaError

FAKE_CRT = (
    "-----BEGIN NEBULA CERTIFICATE-----\n"
    + base64.b64encode(b"fake-ca-cert").decode()
    + "\n-----END NEBULA CERTIFICATE-----\n"
)
FAKE_CRT_FINGERPRINT = hashlib.sha256(b"fake-ca-cert").hexdigest()


def _create_ca(session_factory, name="corp-ca"):
    with session_factory() as session:
        ca = models.CA(
            name=name,
            crt=FAKE_CRT,
            key_encrypted="enc:v1:stored-key",
            fingerprint=FAKE_CRT_FINGERPRINT,
        )
        session.add(ca)
        session.commit()
        return ca.id


def test_auth_me_available_to_any_authenticated_user(client, user_headers):
    resp = client.get("/api/v1/auth/me", headers=user_headers["user"])
    assert resp.status_code == 200
    assert resp.json() == {
        "id": 2,
        "username": "viewer",
        "is_admin": False,
        "role": "viewer",
        "network_ids": [],
        "totp_enabled": False,
    }

    unauth = client.get("/api/v1/auth/me")
    assert unauth.status_code == 401
    body = unauth.json()
    assert body["code"] == "unauthorized"
    assert body["detail"]


def test_admin_only_endpoints_user_gets_403(client, user_headers):
    for path in (
        "/api/v1/cas",
        "/api/v1/users",
        "/api/v1/invitations",
        "/api/v1/settings",
        "/api/v1/audit-events",
    ):
        resp = client.get(path, headers=user_headers["user"])
        assert resp.status_code == 403
        assert resp.json()["code"] == "forbidden"

    # Viewers can list networks, but only networks assigned to them.
    networks = client.get("/api/v1/networks", headers=user_headers["user"])
    assert networks.status_code == 200
    assert networks.json()["items"] == []


def test_cas_crud_and_secret_hiding(
    client, user_headers, monkeypatch, session_factory
):
    monkeypatch.setattr(
        "app.crud.ca.ca_init",
        lambda name, days: {"crt": FAKE_CRT, "key": "top-secret-key"},
    )
    headers = user_headers["admin"]

    created = client.post(
        "/api/v1/cas",
        json={"name": "corp-ca", "valid_days": 3650},
        headers=headers,
    )
    assert created.status_code == 201
    body = created.json()
    assert body["name"] == "corp-ca"
    assert body["fingerprint"] == FAKE_CRT_FINGERPRINT
    assert "key" not in body
    ca_id = body["id"]

    from app.utils.crypto import decrypt_secret, is_encrypted

    with session_factory() as session:
        stored_ca = session.get(models.CA, ca_id)
        assert is_encrypted(stored_ca.key_encrypted)
        assert stored_ca.key_encrypted != "top-secret-key"
        assert decrypt_secret(stored_ca.key_encrypted) == "top-secret-key"

    duplicate = client.post(
        "/api/v1/cas", json={"name": "corp-ca"}, headers=headers
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "ca_name_conflict"

    listed = client.get("/api/v1/cas", headers=headers)
    assert listed.status_code == 200
    listed_body = listed.json()
    assert listed_body["total"] == 1
    assert len(listed_body["items"]) == 1
    assert "key" not in listed_body["items"][0]

    fetched = client.get(f"/api/v1/cas/{ca_id}", headers=headers)
    assert fetched.status_code == 200

    missing = client.get("/api/v1/cas/999", headers=headers)
    assert missing.status_code == 404
    assert missing.json()["code"] == "ca_not_found"

    with session_factory() as session:
        session.add(
            models.Network(name="office", cidr="10.50.0.0/16", ca_id=ca_id)
        )
        session.commit()

    in_use = client.delete(f"/api/v1/cas/{ca_id}", headers=headers)
    assert in_use.status_code == 409
    assert in_use.json()["code"] == "ca_in_use"


def test_ca_creation_failure_returns_error_envelope(
    client, user_headers, monkeypatch
):
    def fail(name, days):
        raise NebulaError("nebula-cert failed")

    monkeypatch.setattr("app.crud.ca.ca_init", fail)
    resp = client.post(
        "/api/v1/cas",
        json={"name": "broken"},
        headers=user_headers["admin"],
    )
    assert resp.status_code == 400
    assert resp.json()["code"] == "certificate_error"


def test_ca_delete_unused(client, user_headers, session_factory):
    headers = user_headers["admin"]
    ca_id = _create_ca(session_factory)
    resp = client.delete(f"/api/v1/cas/{ca_id}", headers=headers)
    assert resp.status_code == 204
    assert client.get(f"/api/v1/cas/{ca_id}", headers=headers).status_code == 404


def test_networks_crud_pagination_and_validation(
    client, user_headers, session_factory
):
    headers = user_headers["admin"]
    ca_id = _create_ca(session_factory)

    invalid = client.post(
        "/api/v1/networks",
        json={"name": "office", "cidr": "bad", "ca_id": ca_id},
        headers=headers,
    )
    assert invalid.status_code == 422
    body = invalid.json()
    assert body["code"] == "validation_error"
    assert "cidr" in body["fields"]

    no_ca = client.post(
        "/api/v1/networks",
        json={"name": "office", "cidr": "10.50.0.0/16", "ca_id": 999},
        headers=headers,
    )
    assert no_ca.status_code == 400
    assert no_ca.json()["code"] == "ca_not_found"

    created = client.post(
        "/api/v1/networks",
        json={
            "name": "office",
            "cidr": "10.50.0.0/16",
            "ca_id": ca_id,
            "dns_domain": "office.nebula",
        },
        headers=headers,
    )
    assert created.status_code == 201
    network = created.json()
    assert network["state_version"] == 1
    network_id = network["id"]

    duplicate = client.post(
        "/api/v1/networks",
        json={"name": "office", "cidr": "10.51.0.0/16", "ca_id": ca_id},
        headers=headers,
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "network_name_conflict"

    for index in range(2):
        resp = client.post(
            "/api/v1/networks",
            json={
                "name": f"net-{index}",
                "cidr": f"10.{60 + index}.0.0/16",
                "ca_id": ca_id,
            },
            headers=headers,
        )
        assert resp.status_code == 201

    page = client.get(
        "/api/v1/networks?limit=2&offset=1", headers=headers
    )
    assert page.status_code == 200
    page_body = page.json()
    assert page_body["total"] == 3
    assert page_body["limit"] == 2
    assert page_body["offset"] == 1
    assert len(page_body["items"]) == 2

    missing = client.get("/api/v1/networks/999", headers=headers)
    assert missing.status_code == 404
    assert missing.json()["code"] == "network_not_found"

    patched = client.patch(
        f"/api/v1/networks/{network_id}",
        json={"dns_domain": "new.nebula"},
        headers=headers,
    )
    assert patched.status_code == 200
    assert patched.json()["dns_domain"] == "new.nebula"
    assert patched.json()["state_version"] == 2

    immutable = client.patch(
        f"/api/v1/networks/{network_id}",
        json={"cidr": "10.99.0.0/16"},
        headers=headers,
    )
    assert immutable.status_code == 400
    assert immutable.json()["code"] == "immutable_field"

    null_name = client.patch(
        f"/api/v1/networks/{network_id}",
        json={"name": None},
        headers=headers,
    )
    assert null_name.status_code == 422
    assert null_name.json()["code"] == "validation_error"


def test_network_status_and_delete_rules(
    client, user_headers, session_factory
):
    headers = user_headers["admin"]
    ca_id = _create_ca(session_factory)
    created = client.post(
        "/api/v1/networks",
        json={
            "name": "office",
            "cidr": "10.50.0.0/16",
            "ca_id": ca_id,
            "dns_domain": "office.nebula",
        },
        headers=headers,
    ).json()
    network_id = created["id"]
    now = datetime.now(timezone.utc)

    with session_factory() as session:
        session.add_all(
            [
                models.Node(
                    name="lh1",
                    ip="10.50.0.1",
                    dns_name="lh1",
                    network_id=network_id,
                    status="active",
                    is_lighthouse=True,
                    is_relay=False,
                    lighthouse_endpoint="vpn.example.com:4242",
                    last_seen=now,
                ),
                models.Node(
                    name="laptop-1",
                    ip="10.50.0.2",
                    dns_name="laptop-1",
                    network_id=network_id,
                    status="active",
                    is_lighthouse=False,
                    is_relay=True,
                    last_seen=now - timedelta(minutes=5),
                ),
                models.Node(
                    name="old",
                    ip="10.50.0.3",
                    dns_name="old",
                    network_id=network_id,
                    status="revoked",
                    is_lighthouse=False,
                    is_relay=False,
                    last_seen=now,
                ),
            ]
        )
        session.commit()

    status_resp = client.get(
        f"/api/v1/networks/{network_id}/status", headers=headers
    )
    assert status_resp.status_code == 200
    status = status_resp.json()
    assert status["peers"] == {
        "total": 2,
        "online": 1,
        "offline": 1,
        "by_presence": {"active": 1, "offline": 1},
        "by_os": {"unknown": 2},
    }
    assert status["lighthouses"] == [
        {
            "peer_id": status["lighthouses"][0]["peer_id"],
            "name": "lh1",
            "online": True,
            "presence": "active",
            "endpoint": "vpn.example.com:4242",
        }
    ]
    assert status["relays"][0]["name"] == "laptop-1"
    assert status["dns"] == {
        "domain": "office.nebula",
        "servers": ["10.50.0.1"],
    }

    blocked = client.delete(f"/api/v1/networks/{network_id}", headers=headers)
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "network_not_empty"

    with session_factory() as session:
        session.query(models.Node).filter(
            models.Node.network_id == network_id
        ).update({"status": "revoked"}, synchronize_session=False)
        session.commit()

    deleted = client.delete(f"/api/v1/networks/{network_id}", headers=headers)
    assert deleted.status_code == 204
    assert (
        client.get(f"/api/v1/networks/{network_id}", headers=headers).status_code
        == 404
    )


def test_unknown_path_error_shape(client):
    resp = client.get("/api/v1/does-not-exist")
    assert resp.status_code == 404
    body = resp.json()
    assert body["code"] == "not_found"
    assert body["detail"]
