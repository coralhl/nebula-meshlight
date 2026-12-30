"""Tests for system settings API and its effects."""

import base64
import hashlib
from datetime import datetime, timedelta, timezone

from app import models
from app.utils import nebula as nebula_utils
from app.utils.crypto import encrypt_secret
from app.utils.security import hash_password
from app.utils.tokens import hash_token

import jwt

FAKE_CRT = (
    "-----BEGIN NEBULA CERTIFICATE-----\n"
    + base64.b64encode(b"settings-cert").decode()
    + "\n-----END NEBULA CERTIFICATE-----\n"
)
FAKE_FP = hashlib.sha256(b"settings-cert").hexdigest()
FAKE_HASH = "sha256:" + "a" * 64


def _create_network(session_factory):
    with session_factory() as session:
        ca = models.CA(
            name="corp-ca",
            crt="ca-crt",
            key_encrypted=encrypt_secret("ca-key"),
            fingerprint="fp",
            valid_until=datetime.now(timezone.utc).replace(tzinfo=None)
            + timedelta(days=3650),
        )
        session.add(ca)
        session.flush()
        network = models.Network(
            name="office",
            cidr="10.50.0.0/16",
            ca_id=ca.id,
            dns_domain="office.nebula",
        )
        session.add(network)
        session.commit()
        return network.id


def test_settings_defaults_and_update(client, user_headers):
    headers = user_headers["admin"]
    resp = client.get("/api/v1/settings", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["external_url"] is None
    assert data["default_setup_key_ttl_hours"] == 24
    assert data["agent_poll_interval_seconds"] == 15
    assert data["peer_cert_valid_days"] == 365

    invalid = client.patch(
        "/api/v1/settings",
        json={"agent_poll_interval_seconds": 0},
        headers=headers,
    )
    assert invalid.status_code == 422
    invalid_url = client.patch(
        "/api/v1/settings",
        json={"external_url": "ftp://bad"},
        headers=headers,
    )
    assert invalid_url.status_code == 422
    null_ttl = client.patch(
        "/api/v1/settings",
        json={"default_setup_key_ttl_hours": None},
        headers=headers,
    )
    assert null_ttl.status_code == 422

    updated = client.patch(
        "/api/v1/settings",
        json={
            "external_url": "https://vpn.example.com/",
            "default_setup_key_ttl_hours": 48,
            "agent_poll_interval_seconds": 30,
            "peer_cert_valid_days": 180,
        },
        headers=headers,
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["external_url"] == "https://vpn.example.com"
    assert body["default_setup_key_ttl_hours"] == 48
    assert body["agent_poll_interval_seconds"] == 30
    assert body["peer_cert_valid_days"] == 180

    cleared = client.patch(
        "/api/v1/settings", json={"external_url": None}, headers=headers
    )
    assert cleared.status_code == 200
    assert cleared.json()["external_url"] is None


def test_settings_change_setup_key_ttl_and_heartbeat_poll(
    client, user_headers, session_factory
):
    headers = user_headers["admin"]
    network_id = _create_network(session_factory)
    client.patch(
        "/api/v1/settings",
        json={"default_setup_key_ttl_hours": 48, "agent_poll_interval_seconds": 30},
        headers=headers,
    )

    before = datetime.now(timezone.utc)
    key = client.post(
        f"/api/v1/networks/{network_id}/setup-keys",
        json={"name": "ttl-check"},
        headers=headers,
    )
    assert key.status_code == 201
    expires = datetime.fromisoformat(key.json()["expires_at"].replace("Z", "+00:00"))
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    assert timedelta(hours=47) <= expires - before <= timedelta(hours=49)

    with session_factory() as session:
        peer = models.Node(
            name="laptop-1",
            ip="10.50.0.2",
            dns_name="laptop-1",
            network_id=network_id,
            status="active",
            public_key="pub",
            agent_token_hash=hash_token("nbat_test"),
        )
        session.add(peer)
        session.commit()

    hb = client.post(
        "/api/agent/v1/heartbeat",
        headers={"Authorization": "Bearer nbat_test"},
        json={
            "applied_state_version": 1,
            "applied_state_hash": FAKE_HASH,
            "agent_version": "0.1.0",
            "hostname": "laptop-1",
            "status": "ok",
        },
    )
    assert hb.status_code == 200, hb.text
    assert hb.json()["next_poll_seconds"] == 30


def test_settings_change_peer_cert_validity(
    client, user_headers, session_factory, monkeypatch
):
    headers = user_headers["admin"]
    network_id = _create_network(session_factory)
    client.patch(
        "/api/v1/settings",
        json={"peer_cert_valid_days": 180},
        headers=headers,
    )
    with session_factory() as session:
        peer = models.Node(
            name="laptop-1",
            ip="10.50.0.2",
            dns_name="laptop-1",
            network_id=network_id,
            status="active",
            public_key="pub",
        )
        session.add(peer)
        session.commit()
        peer_id = peer.id

    captured = {}

    def fake_sign(**kwargs):
        captured.update(kwargs)
        return {"crt": FAKE_CRT}

    monkeypatch.setattr("app.crud.certs.sign_host_public_key", fake_sign)
    resp = client.post(
        f"/api/v1/networks/{network_id}/peers/{peer_id}/reissue-cert",
        headers=headers,
    )
    assert resp.status_code == 202, resp.text
    assert captured["duration_days"] == 180
    assert resp.json()["cert_fingerprint"] == FAKE_FP


def test_settings_secrets_override_env_and_fallback(
    client, session_factory
):
    with session_factory() as session:
        session.add(
            models.User(
                username="admin",
                password_hash=hash_password("correct-horse"),
                is_admin=True,
            )
        )
        session.commit()

    login = client.post(
        "/api/auth/login",
        data={"username": "admin", "password": "correct-horse"},
    )
    assert login.status_code == 200
    old_token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {old_token}"}

    defaults = client.get("/api/v1/settings", headers=headers).json()
    assert defaults["secret_key_source"] == "env"
    assert defaults["access_token_expire_minutes"] == 60
    assert defaults["access_token_expire_minutes_source"] == "env"
    assert defaults["nebula_bin"] == nebula_utils.ENV_NEBULA_BIN
    assert defaults["nebula_bin_source"] == "env"
    assert defaults["nebula_cert_bin"] == nebula_utils.ENV_NEBULA_CERT_BIN
    assert defaults["nebula_cert_bin_source"] == "env"

    short = client.patch(
        "/api/v1/settings", json={"secret_key": "too-short"}, headers=headers
    )
    assert short.status_code == 422

    new_secret = "new-secret-key-0123456789abcdef0123456789abcdef"
    new_paths = {
        "secret_key": new_secret,
        "access_token_expire_minutes": 5,
        "nebula_bin": "/custom/bin/nebula",
        "nebula_cert_bin": "/custom/bin/nebula-cert",
    }
    missing_step_up = client.patch(
        "/api/v1/settings", json=new_paths, headers=headers
    )
    assert missing_step_up.status_code == 403
    assert missing_step_up.json()["code"] == "step_up_required"
    step_up = client.post(
        "/api/v1/auth/step-up",
        json={"password": "correct-horse"},
        headers=headers,
    )
    assert step_up.status_code == 200, step_up.text
    step_headers = {
        **headers,
        "X-Step-Up-Token": step_up.json()["step_up_token"],
    }
    updated = client.patch(
        "/api/v1/settings", json=new_paths, headers=step_headers
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert "secret_key" not in body
    assert body["secret_key_source"] == "settings"
    assert body["access_token_expire_minutes"] == 5
    assert body["access_token_expire_minutes_source"] == "settings"
    assert body["nebula_bin"] == "/custom/bin/nebula"
    assert body["nebula_bin_source"] == "settings"
    assert body["nebula_cert_bin"] == "/custom/bin/nebula-cert"
    assert body["nebula_cert_bin_source"] == "settings"
    assert nebula_utils.NEBULA_BIN == "/custom/bin/nebula"
    assert nebula_utils.NEBULA_CERT_BIN == "/custom/bin/nebula-cert"

    with session_factory() as session:
        row = session.get(models.SystemSettings, 1)
        assert row.secret_key_encrypted
        assert new_secret not in row.secret_key_encrypted

    # Old token is signed with the old key and is now rejected.
    old = client.get("/api/v1/auth/me", headers=headers)
    assert old.status_code == 401

    new_login = client.post(
        "/api/auth/login",
        data={"username": "admin", "password": "correct-horse"},
    )
    assert new_login.status_code == 200
    new_token = new_login.json()["access_token"]
    payload = jwt.decode(new_token, new_secret, algorithms=["HS256"])
    remaining = payload["exp"] - int(datetime.now(timezone.utc).timestamp())
    assert 120 <= remaining <= 330
    new_headers = {"Authorization": f"Bearer {new_token}"}

    reset_step_up = client.post(
        "/api/v1/auth/step-up",
        json={"password": "correct-horse"},
        headers=new_headers,
    )
    assert reset_step_up.status_code == 200, reset_step_up.text
    reset = client.patch(
        "/api/v1/settings",
        json={
            "secret_key": None,
            "access_token_expire_minutes": None,
            "nebula_bin": None,
            "nebula_cert_bin": None,
        },
        headers={
            **new_headers,
            "X-Step-Up-Token": reset_step_up.json()["step_up_token"],
        },
    )
    assert reset.status_code == 200, reset.text
    body = reset.json()
    assert body["secret_key_source"] == "env"
    assert body["access_token_expire_minutes"] == 60
    assert body["access_token_expire_minutes_source"] == "env"
    assert body["nebula_bin"] == nebula_utils.ENV_NEBULA_BIN
    assert body["nebula_bin_source"] == "env"
    assert nebula_utils.NEBULA_BIN == nebula_utils.ENV_NEBULA_BIN
    assert nebula_utils.NEBULA_CERT_BIN == nebula_utils.ENV_NEBULA_CERT_BIN

    # After reset, tokens signed with the env secret work again.
    final_login = client.post(
        "/api/auth/login",
        data={"username": "admin", "password": "correct-horse"},
    )
    assert final_login.status_code == 200
    assert (
        client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {final_login.json()['access_token']}"},
        ).status_code
        == 200
    )
