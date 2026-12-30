"""Tests for first-run setup endpoints."""

from app import models


def test_setup_status_and_first_admin(client, session_factory):
    empty = client.get("/api/setup/status")
    assert empty.status_code == 200
    body = empty.json()
    assert body["needs_setup"] is True
    assert body["setup_complete"] is False
    assert body["has_admin"] is False
    assert body["users"] == 0

    short = client.post(
        "/api/setup/admin",
        json={"username": "admin", "password": "short"},
    )
    assert short.status_code == 422

    created = client.post(
        "/api/setup/admin",
        json={"username": "admin", "password": "correct-horse"},
    )
    assert created.status_code == 201
    assert created.json()["username"] == "admin"
    assert created.json()["is_admin"] is True

    with session_factory() as session:
        user = session.query(models.User).filter_by(username="admin").one()
        assert user.password_hash != "correct-horse"

    second = client.post(
        "/api/setup/admin",
        json={"username": "other", "password": "correct-horse"},
    )
    assert second.status_code == 409
    assert second.json()["code"] == "already_initialized"

    status = client.get("/api/setup/status").json()
    assert status["has_admin"] is True
    assert status["needs_setup"] is False

    login = client.post(
        "/api/auth/login",
        data={"username": "admin", "password": "correct-horse"},
    )
    assert login.status_code == 200
    assert login.json()["access_token"]


def test_setup_complete_when_all_parts_exist(client, session_factory):
    with session_factory() as session:
        ca = models.CA(
            name="ca",
            crt="crt",
            key_encrypted="enc:v1:x",
            fingerprint="fp",
        )
        session.add(ca)
        session.flush()
        network = models.Network(
            name="office", cidr="10.50.0.0/16", ca_id=ca.id
        )
        session.add(network)
        session.flush()
        peer = models.Node(
            name="lh1",
            ip="10.50.0.1",
            dns_name="lh1",
            network_id=network.id,
            status="active",
            is_lighthouse=True,
            lighthouse_endpoint="vpn.example.com:4242",
        )
        session.add(peer)
        session.add(
            models.User(
                username="admin", password_hash="x", is_admin=True
            )
        )
        session.commit()

    status = client.get("/api/setup/status").json()
    assert status["setup_complete"] is True
    assert status["has_lighthouse"] is True
