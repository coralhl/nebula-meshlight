"""Security utilities tests: crypto, passwords, tokens, rate limiting."""

import subprocess
from pathlib import Path

import jwt
import pytest

from app import models
from app.config import ALGORITHM, SECRET_KEY
from app.utils.crypto import (
    SECRET_PREFIX,
    SecretError,
    decrypt_secret,
    encrypt_secret,
    is_encrypted,
)
from app.utils.nebula import sign_host_public_key
from app.utils.rate_limit import SlidingWindowRateLimiter, login_rate_limiter
from app.utils.security import (
    create_access_token,
    hash_password,
    verify_password,
)


def test_secret_encryption_roundtrip_and_tamper():
    encrypted = encrypt_secret("ca-private-key")
    assert is_encrypted(encrypted)
    assert encrypted.startswith(SECRET_PREFIX)
    assert encrypted != "ca-private-key"
    assert decrypt_secret(encrypted) == "ca-private-key"

    with pytest.raises(SecretError):
        decrypt_secret("plaintext")
    with pytest.raises(SecretError):
        decrypt_secret(encrypted[:-4] + "AAAA")


def test_password_hashing_with_bcrypt():
    hashed = hash_password("correct-password")
    assert hashed != "correct-password"
    assert verify_password("correct-password", hashed)
    assert not verify_password("wrong-password", hashed)
    assert not verify_password("anything", "not-a-bcrypt-hash")


def test_access_token_contains_exp_and_verifies():
    token = create_access_token({"sub": "1", "username": "admin"})
    payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    assert payload["sub"] == "1"
    assert payload["username"] == "admin"
    assert "exp" in payload


def test_rate_limiter_blocks_and_resets():
    limiter = SlidingWindowRateLimiter(max_attempts=2, window_seconds=60)
    assert limiter.is_blocked("client") == (False, 0)
    limiter.record_failure("client")
    assert limiter.is_blocked("client") == (False, 0)
    limiter.record_failure("client")
    blocked, retry_after = limiter.is_blocked("client")
    assert blocked is True
    assert retry_after >= 1
    limiter.reset("client")
    assert limiter.is_blocked("client") == (False, 0)


def test_sign_host_public_key_command(monkeypatch, tmp_path):
    captured = {}
    fake_crt = "-----BEGIN NEBULA CERTIFICATE-----\nZg==\n-----END NEBULA CERTIFICATE-----\n"

    def fake_run(cmd, input_data=None, check=True):
        captured["cmd"] = cmd
        out_path = Path(cmd[cmd.index("-out-crt") + 1])
        out_path.write_text(fake_crt)
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    monkeypatch.setattr("app.utils.nebula._run", fake_run)
    result = sign_host_public_key(
        name="laptop-1",
        networks="10.50.0.2/16",
        public_key="PUBLIC-KEY",
        duration_days=365,
        ca_crt="CA-CRT",
        ca_key="CA-KEY",
        groups=["servers", "web"],
        unsafe_networks=["192.168.10.0/24"],
    )
    assert result == {"crt": fake_crt}
    cmd = captured["cmd"]
    assert cmd[1] == "sign"
    assert cmd[cmd.index("-name") + 1] == "laptop-1"
    assert cmd[cmd.index("-networks") + 1] == "10.50.0.2/16"
    assert cmd[cmd.index("-duration") + 1] == "8760h"
    assert cmd[cmd.index("-groups") + 1] == "servers,web"
    assert cmd[cmd.index("-unsafe-networks") + 1] == "192.168.10.0/24"
    assert "-in-pub" in cmd
    pub_path = Path(cmd[cmd.index("-in-pub") + 1])
    out_path = Path(cmd[cmd.index("-out-crt") + 1])
    assert not pub_path.exists()
    assert not out_path.exists()


def test_login_throttles_after_failures(client, session_factory):
    login_rate_limiter.reset("testclient")
    try:
        with session_factory() as session:
            session.add(
                models.User(
                    username="alice",
                    password_hash=hash_password("correct"),
                    is_admin=True,
                )
            )
            session.commit()

        ok = client.post(
            "/api/auth/login",
            data={"username": "alice", "password": "correct"},
        )
        assert ok.status_code == 200
        assert ok.json()["token_type"] == "bearer"

        for _ in range(5):
            bad = client.post(
                "/api/auth/login",
                data={"username": "alice", "password": "wrong"},
            )
            assert bad.status_code == 401
            assert bad.json()["code"] == "unauthorized"

        blocked = client.post(
            "/api/auth/login",
            data={"username": "alice", "password": "correct"},
        )
        assert blocked.status_code == 429
        assert blocked.json()["code"] == "rate_limited"
        assert blocked.headers["Retry-After"]
    finally:
        login_rate_limiter.reset("testclient")
