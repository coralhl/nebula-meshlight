"""Tests for TOTP, recovery codes and step-up reauthentication."""

from datetime import datetime, timedelta, timezone

import jwt
import pyotp

from app import models
from app.config import ALGORITHM, SECRET_KEY
from app.utils.crypto import decrypt_secret, encrypt_secret, is_encrypted
from app.utils.rate_limit import login_rate_limiter, two_factor_rate_limiter
from app.utils.security import create_access_token, hash_password
from app.utils.tokens import hash_token
from app.utils.two_factor import hash_recovery_code


def _create_user(
    session_factory,
    username="alice",
    password="correct-horse",
    role="viewer",
):
    with session_factory() as session:
        user = models.User(
            username=username,
            password_hash=hash_password(password),
            role=role,
            is_admin=role == "system_admin",
        )
        session.add(user)
        session.commit()
        return user.id


def _auth_headers(user_id: int) -> dict[str, str]:
    return {
        "Authorization": "Bearer "
        + create_access_token({"sub": str(user_id)})
    }


def _login(client, username="alice", password="correct-horse"):
    return client.post(
        "/api/auth/login",
        data={"username": username, "password": password},
    )


def _enable_totp(client, headers):
    setup = client.post("/api/v1/auth/2fa/setup", headers=headers)
    assert setup.status_code == 200, setup.text
    secret = setup.json()["secret"]
    code = pyotp.TOTP(secret).now()
    enabled = client.post(
        "/api/v1/auth/2fa/enable", json={"code": code}, headers=headers
    )
    assert enabled.status_code == 200, enabled.text
    return secret, enabled.json()["recovery_codes"]


def test_totp_enrollment_encrypts_secret_and_hashes_recovery_codes(
    client, session_factory
):
    login_rate_limiter.reset("testclient")
    two_factor_rate_limiter.reset("twofa:testclient")
    user_id = _create_user(session_factory)
    headers = _auth_headers(user_id)

    me = client.get("/api/v1/auth/me", headers=headers).json()
    assert me["totp_enabled"] is False
    status = client.get("/api/v1/auth/2fa/status", headers=headers).json()
    assert status == {"totp_enabled": False, "recovery_codes_remaining": 0}

    setup = client.post("/api/v1/auth/2fa/setup", headers=headers)
    assert setup.status_code == 200, setup.text
    secret = setup.json()["secret"]
    assert "otpauth://totp/" in setup.json()["otpauth_uri"]
    assert secret in setup.json()["otpauth_uri"]

    with session_factory() as session:
        row = session.query(models.UserTotp).filter_by(user_id=user_id).one()
        assert row.confirmed_at is None
        assert is_encrypted(row.secret_encrypted)
        assert secret not in row.secret_encrypted
        assert decrypt_secret(row.secret_encrypted) == secret

    valid_code = pyotp.TOTP(secret).now()
    wrong_code = "000000" if valid_code != "000000" else "111111"
    bad = client.post(
        "/api/v1/auth/2fa/enable", json={"code": wrong_code}, headers=headers
    )
    assert bad.status_code == 400
    assert bad.json()["code"] == "invalid_two_factor_code"
    assert client.post(
        "/api/v1/auth/2fa/enable", json={"code": "12345"}, headers=headers
    ).status_code == 422

    enabled = client.post(
        "/api/v1/auth/2fa/enable", json={"code": valid_code}, headers=headers
    )
    assert enabled.status_code == 200, enabled.text
    body = enabled.json()
    assert body["totp_enabled"] is True
    codes = body["recovery_codes"]
    assert len(codes) == 10
    assert len(set(codes)) == 10
    for code in codes:
        assert len(code) == 19 and code.count("-") == 3

    with session_factory() as session:
        row = session.query(models.UserTotp).filter_by(user_id=user_id).one()
        assert row.confirmed_at is not None
        stored = (
            session.query(models.UserRecoveryCode)
            .filter_by(user_id=user_id)
            .all()
        )
        assert len(stored) == 10
        stored_hashes = {item.code_hash for item in stored}
        assert stored_hashes == {hash_recovery_code(code) for code in codes}
        assert not stored_hashes & set(codes)
        assert all(item.used_at is None for item in stored)

    status = client.get("/api/v1/auth/2fa/status", headers=headers).json()
    assert status == {"totp_enabled": True, "recovery_codes_remaining": 10}
    assert client.get("/api/v1/auth/me", headers=headers).json()["totp_enabled"] is True
    assert client.post("/api/v1/auth/2fa/setup", headers=headers).status_code == 409
    assert client.post(
        "/api/v1/auth/2fa/enable", json={"code": valid_code}, headers=headers
    ).status_code == 409

    with session_factory() as session:
        action = (
            session.query(models.AuditEvent)
            .filter_by(action="auth.2fa_enabled")
            .one()
        )
        assert action.user_id == user_id


def test_two_step_login_totp_recovery_code_and_rate_limit(
    client, session_factory
):
    login_rate_limiter.reset("testclient")
    two_factor_rate_limiter.reset("twofa:testclient")
    user_id = _create_user(session_factory)
    headers = _auth_headers(user_id)
    secret, recovery_codes = _enable_totp(client, headers)

    first = _login(client)
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["mfa_required"] is True
    assert "access_token" not in body
    pending = body["pending_token"]

    # Pending token cannot be used as an access token.
    assert (
        client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {pending}"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/auth/2fa/verify",
            json={"pending_token": "garbage-token", "code": "123456"},
        ).status_code
        == 401
    )
    wrong_code = "000000" if pyotp.TOTP(secret).now() != "000000" else "111111"
    bad = client.post(
        "/api/auth/2fa/verify",
        json={"pending_token": pending, "code": wrong_code},
    )
    assert bad.status_code == 401
    assert bad.json()["code"] == "invalid_two_factor_code"

    verified = client.post(
        "/api/auth/2fa/verify",
        json={
            "pending_token": pending,
            "code": pyotp.TOTP(secret).now(),
        },
    )
    assert verified.status_code == 200, verified.text
    token = verified.json()["access_token"]
    me = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert me.status_code == 200
    assert me.json()["totp_enabled"] is True
    with session_factory() as session:
        audit = (
            session.query(models.AuditEvent)
            .filter_by(action="auth.login", user_id=user_id)
            .one()
        )
        assert audit.details == {"mfa": True}

    # Recovery code works once, case/spacing insensitive; second use fails.
    second = _login(client)
    assert second.json()["mfa_required"] is True
    first_code = recovery_codes[0]
    normalized = first_code.replace("-", "").upper()
    recovered = client.post(
        "/api/auth/2fa/verify",
        json={
            "pending_token": second.json()["pending_token"],
            "code": normalized,
        },
    )
    assert recovered.status_code == 200, recovered.text
    third = _login(client)
    reused = client.post(
        "/api/auth/2fa/verify",
        json={
            "pending_token": third.json()["pending_token"],
            "code": first_code,
        },
    )
    assert reused.status_code == 401
    assert reused.json()["code"] == "invalid_two_factor_code"
    used_second = client.post(
        "/api/auth/2fa/verify",
        json={
            "pending_token": third.json()["pending_token"],
            "code": recovery_codes[1],
        },
    )
    assert used_second.status_code == 200
    status_headers = {
        "Authorization": f"Bearer {used_second.json()['access_token']}"
    }
    assert (
        client.get("/api/v1/auth/2fa/status", headers=status_headers).json()[
            "recovery_codes_remaining"
        ]
        == 8
    )

    # Repeated wrong codes are throttled.
    two_factor_rate_limiter.reset("twofa:testclient")
    fourth = _login(client)
    pending4 = fourth.json()["pending_token"]
    for _ in range(5):
        resp = client.post(
            "/api/auth/2fa/verify",
            json={"pending_token": pending4, "code": wrong_code},
        )
        assert resp.status_code == 401
    blocked = client.post(
        "/api/auth/2fa/verify",
        json={"pending_token": pending4, "code": wrong_code},
    )
    assert blocked.status_code == 429
    assert blocked.json()["code"] == "rate_limited"
    assert blocked.headers["Retry-After"]
    two_factor_rate_limiter.reset("twofa:testclient")


def _step_up(client, headers, password="correct-horse", code=None):
    body = {"password": password}
    if code is not None:
        body["code"] = code
    return client.post("/api/v1/auth/step-up", json=body, headers=headers)


def _create_network(session_factory, ca_name="ca"):
    with session_factory() as session:
        ca = models.CA(
            name=ca_name,
            crt="ca-crt",
            key_encrypted=encrypt_secret("ca-key"),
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
            name="laptop",
            ip="10.50.0.2",
            dns_name="laptop",
            network_id=network.id,
            status="active",
            public_key="pub",
            agent_token_hash=hash_token("nbat_peer"),
        )
        session.add(peer)
        session.commit()
        return ca.id, network.id, peer.id


def test_step_up_protects_sensitive_endpoints(
    client, session_factory
):
    login_rate_limiter.reset("testclient")
    two_factor_rate_limiter.reset("testclient")
    admin_id = _create_user(
        session_factory, username="root", role="system_admin"
    )
    viewer_id = _create_user(session_factory, username="viewer")
    assert admin_id and viewer_id
    login = _login(client, username="root")
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    ca_id, network_id, peer_id = _create_network(session_factory)
    with session_factory() as session:
        spare = models.CA(
            name="spare",
            crt="ca-crt",
            key_encrypted=encrypt_secret("ca-key"),
            fingerprint="fp2",
        )
        session.add(spare)
        session.commit()
        spare_id = spare.id

    # No step-up header: sensitive endpoints fail closed.
    for method, path, body in (
        ("DELETE", f"/api/v1/cas/{spare_id}", None),
        ("DELETE", f"/api/v1/networks/{network_id}/peers/{peer_id}", None),
        (
            "POST",
            f"/api/v1/networks/{network_id}/peers/{peer_id}/rotate-token",
            None,
        ),
        (
            "PATCH",
            "/api/v1/settings",
            {"secret_key": "new-secret-key-0123456789abcdef0123456789abcdef"},
        ),
    ):
        kwargs = {"headers": headers}
        if body is not None:
            kwargs["json"] = body
        resp = client.request(method, path, **kwargs)
        assert resp.status_code == 403, (method, path, resp.text)
        assert resp.json()["code"] == "step_up_required"

    wrong = _step_up(client, headers, password="wrong")
    assert wrong.status_code == 401
    assert wrong.json()["code"] == "invalid_credentials"
    expired_token = jwt.encode(
        {
            "sub": str(admin_id),
            "purpose": "step_up",
            "exp": datetime.now(timezone.utc) - timedelta(seconds=1),
        },
        SECRET_KEY,
        algorithm=ALGORITHM,
    )
    expired = client.delete(
        f"/api/v1/cas/{spare_id}",
        headers={**headers, "X-Step-Up-Token": expired_token},
    )
    assert expired.status_code == 403
    assert expired.json()["code"] == "step_up_required"

    step_up = _step_up(client, headers)
    assert step_up.status_code == 200, step_up.text
    step_up_token = step_up.json()["step_up_token"]
    assert step_up.json()["expires_in_seconds"] == 300

    # A step-up token is not an access token.
    assert (
        client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {step_up_token}"},
        ).status_code
        == 401
    )
    # Step-up token is bound to the user.
    viewer_headers = _auth_headers(viewer_id)
    assert (
        client.delete(
            f"/api/v1/cas/{spare_id}",
            headers={**viewer_headers, "X-Step-Up-Token": step_up_token},
        ).status_code
        == 403
    )

    step_headers = {**headers, "X-Step-Up-Token": step_up_token}
    assert client.delete(
        f"/api/v1/cas/{spare_id}", headers=step_headers
    ).status_code == 204
    rotated = client.post(
        f"/api/v1/networks/{network_id}/peers/{peer_id}/rotate-token",
        headers=step_headers,
    )
    assert rotated.status_code == 200, rotated.text
    assert rotated.json()["agent_token"].startswith("nbat_")
    revoked = client.delete(
        f"/api/v1/networks/{network_id}/peers/{peer_id}",
        headers=step_headers,
    )
    assert revoked.status_code == 204
    assert client.delete(
        f"/api/v1/networks/{network_id}", headers=step_headers
    ).status_code == 204
    assert client.delete(
        f"/api/v1/cas/{ca_id}", headers=step_headers
    ).status_code == 204

    updated = client.patch(
        "/api/v1/settings",
        json={"secret_key": "new-secret-key-0123456789abcdef0123456789abcdef"},
        headers=step_headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["secret_key_source"] == "settings"


def test_step_up_requires_totp_and_2fa_disable_needs_step_up(
    client, session_factory
):
    login_rate_limiter.reset("testclient")
    two_factor_rate_limiter.reset("twofa:testclient")
    two_factor_rate_limiter.reset("stepup:testclient")
    user_id = _create_user(session_factory)
    headers = _auth_headers(user_id)
    secret, recovery_codes = _enable_totp(client, headers)

    assert _step_up(client, headers).status_code == 400
    assert _step_up(client, headers).json()["code"] == "two_factor_required"
    wrong_code = "000000" if pyotp.TOTP(secret).now() != "000000" else "111111"
    bad = _step_up(client, headers, code=wrong_code)
    assert bad.status_code == 401
    assert bad.json()["code"] == "invalid_two_factor_code"

    good = _step_up(client, headers, code=pyotp.TOTP(secret).now())
    assert good.status_code == 200, good.text
    step_headers = {
        **headers,
        "X-Step-Up-Token": good.json()["step_up_token"],
    }
    assert client.post(
        "/api/v1/auth/2fa/disable", headers=headers
    ).status_code == 403

    # Recovery code also works for step-up.
    recovery_step = _step_up(client, headers, code=recovery_codes[0])
    assert recovery_step.status_code == 200, recovery_step.text

    disabled = client.post("/api/v1/auth/2fa/disable", headers=step_headers)
    assert disabled.status_code == 200, disabled.text
    assert disabled.json() == {
        "totp_enabled": False,
        "recovery_codes_remaining": 0,
    }
    with session_factory() as session:
        assert (
            session.query(models.UserTotp).filter_by(user_id=user_id).count()
            == 0
        )
        assert (
            session.query(models.UserRecoveryCode)
            .filter_by(user_id=user_id)
            .count()
            == 0
        )
        actions = {
            row.action
            for row in session.query(models.AuditEvent)
            .filter_by(user_id=user_id)
            .all()
        }
        assert {"auth.step_up", "auth.2fa_enabled", "auth.2fa_disabled"} <= actions
    # Without 2FA login returns an access token directly again.
    login = _login(client)
    assert login.status_code == 200
    assert "access_token" in login.json()
    assert "mfa_required" not in login.json()
