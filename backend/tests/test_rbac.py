"""Tests for RBAC roles, network permissions and invitations."""

from datetime import datetime, timedelta, timezone

from app import models
from app.utils.crypto import encrypt_secret
from app.utils.security import create_access_token, hash_password
from app.utils.tokens import hash_token


def _setup_networks(session_factory):
    with session_factory() as session:
        ca = models.CA(
            name="ca",
            crt="ca-crt",
            key_encrypted=encrypt_secret("ca-key"),
            fingerprint="fp",
        )
        session.add(ca)
        session.flush()
        net1 = models.Network(name="office", cidr="10.50.0.0/16", ca_id=ca.id)
        net2 = models.Network(name="lab", cidr="10.60.0.0/16", ca_id=ca.id)
        session.add_all([net1, net2])
        session.commit()
        return net1.id, net2.id


def _headers_for(user_id: int) -> dict[str, str]:
    token = create_access_token({"sub": str(user_id)})
    return {"Authorization": f"Bearer {token}"}


def _create_user(
    session_factory,
    username,
    role,
    *,
    network_ids=(),
    is_admin=None,
    password="correct-horse",
):
    with session_factory() as session:
        if is_admin is None:
            is_admin = role == "system_admin"
        user = models.User(
            username=username,
            password_hash=hash_password(password),
            role=role,
            is_admin=is_admin,
        )
        session.add(user)
        session.flush()
        for network_id in network_ids:
            session.add(
                models.UserNetworkPermission(
                    user_id=user.id, network_id=network_id
                )
            )
        session.commit()
        return user.id


def test_roles_and_network_permissions(client, user_headers, session_factory):
    net1, net2 = _setup_networks(session_factory)
    viewer_id = _create_user(
        session_factory, "viewer1", "viewer", network_ids=[net1]
    )
    net_admin_id = _create_user(
        session_factory, "netadmin1", "network_admin", network_ids=[net1]
    )
    viewer = _headers_for(viewer_id)
    net_admin = _headers_for(net_admin_id)
    admin = user_headers["admin"]

    # System admin sees all networks.
    resp = client.get("/api/v1/networks", headers=admin)
    assert resp.status_code == 200
    assert {item["id"] for item in resp.json()["items"]} == {net1, net2}

    # Viewer sees only assigned network and has read-only access.
    resp = client.get("/api/v1/networks", headers=viewer)
    assert resp.status_code == 200
    assert [item["id"] for item in resp.json()["items"]] == [net1]
    assert client.get(f"/api/v1/networks/{net1}/groups", headers=viewer).status_code == 200
    denied = client.post(
        f"/api/v1/networks/{net1}/groups",
        json={"name": "servers"},
        headers=viewer,
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "forbidden"
    assert client.get(f"/api/v1/networks/{net2}/groups", headers=viewer).status_code == 403
    assert client.get("/api/v1/cas", headers=viewer).status_code == 403

    # Network admin can write within assigned networks, not elsewhere.
    assert client.get(f"/api/v1/networks/{net1}/groups", headers=net_admin).status_code == 200
    created = client.post(
        f"/api/v1/networks/{net1}/groups",
        json={"name": "servers"},
        headers=net_admin,
    )
    assert created.status_code == 201, created.text
    assert client.get(f"/api/v1/networks/{net2}/groups", headers=net_admin).status_code == 403
    denied = client.post(
        f"/api/v1/networks/{net2}/groups",
        json={"name": "servers"},
        headers=net_admin,
    )
    assert denied.status_code == 403
    assert client.patch(
        f"/api/v1/networks/{net1}",
        json={"name": "office-renamed"},
        headers=net_admin,
    ).status_code == 200
    assert client.get("/api/v1/settings", headers=net_admin).status_code == 403
    assert client.get("/api/v1/users", headers=net_admin).status_code == 403

    # System admin can access any network.
    assert client.get(f"/api/v1/networks/{net2}/groups", headers=admin).status_code == 200


def test_users_crud_permissions_and_audit(
    client, user_headers, session_factory
):
    net1, net2 = _setup_networks(session_factory)
    viewer_id = _create_user(session_factory, "viewer1", "viewer")
    admin = user_headers["admin"]

    listed = client.get("/api/v1/users", headers=admin)
    assert listed.status_code == 200
    assert {item["username"] for item in listed.json()} >= {"admin", "viewer1"}

    updated = client.patch(
        f"/api/v1/users/{viewer_id}",
        json={"role": "network_admin", "network_ids": [net1, net2]},
        headers=admin,
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["role"] == "network_admin"
    assert body["is_admin"] is False
    assert body["network_ids"] == [net1, net2]

    # System admin does not keep per-network grants.
    admin_id = client.get("/api/v1/auth/me", headers=admin).json()["id"]
    promoted = client.patch(
        f"/api/v1/users/{viewer_id}",
        json={"role": "system_admin"},
        headers=admin,
    )
    assert promoted.status_code == 200, promoted.text
    assert promoted.json()["is_admin"] is True
    assert promoted.json()["network_ids"] == []
    assert client.patch(
        f"/api/v1/users/{viewer_id}",
        json={"role": "viewer"},
        headers=admin,
    ).status_code == 200

    missing_network = client.patch(
        f"/api/v1/users/{viewer_id}",
        json={"network_ids": [999]},
        headers=admin,
    )
    assert missing_network.status_code == 400
    assert missing_network.json()["code"] == "network_not_found"
    assert client.patch(
        f"/api/v1/users/{viewer_id}",
        json={"network_ids": [net1, net1]},
        headers=admin,
    ).status_code == 422

    self_demote = client.patch(
        f"/api/v1/users/{admin_id}",
        json={"role": "viewer"},
        headers=admin,
    )
    assert self_demote.status_code == 400
    assert self_demote.json()["code"] == "cannot_demote_self"
    self_delete = client.delete(f"/api/v1/users/{admin_id}", headers=admin)
    assert self_delete.status_code == 400
    assert self_delete.json()["code"] == "cannot_delete_self"

    deleted = client.delete(f"/api/v1/users/{viewer_id}", headers=admin)
    assert deleted.status_code == 204
    assert client.patch(
        f"/api/v1/users/{viewer_id}",
        json={"role": "viewer"},
        headers=admin,
    ).status_code == 404

    with session_factory() as session:
        actions = {
            row.action
            for row in session.query(models.AuditEvent)
            .filter(models.AuditEvent.object_type == "user")
            .all()
        }
        assert {"user.update", "user.delete"} <= actions


def test_invitation_create_accept_single_use_and_login(
    client, user_headers, session_factory
):
    net1, net2 = _setup_networks(session_factory)
    admin = user_headers["admin"]

    created = client.post(
        "/api/v1/invitations",
        json={
            "role": "network_admin",
            "network_ids": [net1],
            "expires_in_hours": 24,
        },
        headers=admin,
    )
    assert created.status_code == 201, created.text
    invitation = created.json()
    token = invitation["token"]
    assert token.startswith("nbinv_")
    assert invitation["role"] == "network_admin"
    assert invitation["network_ids"] == [net1]

    with session_factory() as session:
        stored = session.get(models.Invitation, invitation["id"])
        assert stored.token_hash == hash_token(token)
        assert stored.token_hash != token
        assert stored.used_at is None

    public = client.get(f"/api/invitations/{token}")
    assert public.status_code == 200, public.text
    body = public.json()
    assert body["role"] == "network_admin"
    assert body["networks"] == [{"id": net1, "name": "office"}]
    assert "token" not in body

    # Short password and duplicate username are rejected without consuming token.
    assert client.post(
        f"/api/invitations/{token}/accept",
        json={"username": "newadmin", "password": "short"},
    ).status_code == 422
    duplicate = client.post(
        f"/api/invitations/{token}/accept",
        json={"username": "admin", "password": "correct-horse"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "username_taken"

    accepted = client.post(
        f"/api/invitations/{token}/accept",
        json={"username": "newadmin", "password": "correct-horse"},
    )
    assert accepted.status_code == 201, accepted.text
    user = accepted.json()
    assert user["username"] == "newadmin"
    assert user["role"] == "network_admin"
    assert user["is_admin"] is False
    assert user["network_ids"] == [net1]

    reused = client.post(
        f"/api/invitations/{token}/accept",
        json={"username": "another", "password": "correct-horse"},
    )
    assert reused.status_code == 410
    assert reused.json()["code"] == "invitation_invalid"
    assert client.delete(
        f"/api/v1/invitations/{invitation['id']}", headers=admin
    ).status_code == 409
    assert client.get(f"/api/invitations/{token}").status_code == 410

    # Invited user can log in and is restricted to the assigned network.
    login = client.post(
        "/api/auth/login",
        data={"username": "newadmin", "password": "correct-horse"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    me = client.get("/api/v1/auth/me", headers=headers).json()
    assert me["role"] == "network_admin"
    assert me["network_ids"] == [net1]
    networks = client.get("/api/v1/networks", headers=headers).json()
    assert [item["id"] for item in networks["items"]] == [net1]
    assert client.get(f"/api/v1/networks/{net2}/groups", headers=headers).status_code == 403

    with session_factory() as session:
        stored = session.get(models.Invitation, invitation["id"])
        assert stored.used_at is not None
        assert stored.used_by_id == user["id"]
        actions = {
            row.action
            for row in session.query(models.AuditEvent)
            .filter(models.AuditEvent.action.like("invitation.%"))
            .all()
        }
        assert {"invitation.create", "invitation.accept"} <= actions


def test_invitation_revoke_expiry_and_validation(
    client, user_headers, session_factory
):
    net1, _net2 = _setup_networks(session_factory)
    admin = user_headers["admin"]

    created = client.post(
        "/api/v1/invitations",
        json={"role": "viewer", "network_ids": [net1]},
        headers=admin,
    )
    assert created.status_code == 201
    inv_id = created.json()["id"]
    token = created.json()["token"]
    revoked = client.delete(f"/api/v1/invitations/{inv_id}", headers=admin)
    assert revoked.status_code == 204
    assert client.get(f"/api/invitations/{token}").status_code == 410
    assert client.post(
        f"/api/invitations/{token}/accept",
        json={"username": "late", "password": "correct-horse"},
    ).status_code == 410
    # Revocation is idempotent.
    assert client.delete(f"/api/v1/invitations/{inv_id}", headers=admin).status_code == 204

    with session_factory() as session:
        expired = models.Invitation(
            token_hash=hash_token("nbinv_expired"),
            role="viewer",
            network_ids=[net1],
            expires_at=datetime.now(timezone.utc) - timedelta(hours=1),
        )
        session.add(expired)
        session.commit()
    expired_resp = client.get("/api/invitations/nbinv_expired")
    assert expired_resp.status_code == 410
    assert expired_resp.json()["code"] == "invitation_expired"
    assert client.get("/api/invitations/nbinv_unknown").status_code == 404

    # System admin invitations ignore network grants.
    sys_inv = client.post(
        "/api/v1/invitations",
        json={"role": "system_admin", "network_ids": [net1]},
        headers=admin,
    )
    assert sys_inv.status_code == 201
    assert sys_inv.json()["network_ids"] == []
    assert client.post(
        "/api/v1/invitations",
        json={"role": "viewer", "network_ids": [999]},
        headers=admin,
    ).status_code == 400
    listed = client.get("/api/v1/invitations", headers=admin)
    assert listed.status_code == 200
    assert len(listed.json()) >= 2
    assert all("token" not in item for item in listed.json())
