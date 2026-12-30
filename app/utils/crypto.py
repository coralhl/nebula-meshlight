"""Authenticated encryption for secrets stored in the database."""

from cryptography.fernet import Fernet, InvalidToken

from app.config import NEBULA_MASTER_KEY

SECRET_PREFIX = "enc:v1:"
_fernet = Fernet(NEBULA_MASTER_KEY.encode("utf-8"))


class SecretError(Exception):
    """Raised when a stored secret cannot be encrypted or decrypted."""


def is_encrypted(value: str) -> bool:
    """Return True if the value has the application encryption prefix."""
    return value.startswith(SECRET_PREFIX)


def encrypt_secret(plaintext: str) -> str:
    """Encrypt a secret for storage using the master key."""
    token = _fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")
    return f"{SECRET_PREFIX}{token}"


def decrypt_secret(value: str) -> str:
    """Decrypt a stored secret. Fails closed for unencrypted values."""
    if not is_encrypted(value):
        raise SecretError("Stored secret is not encrypted")
    try:
        return _fernet.decrypt(
            value[len(SECRET_PREFIX) :].encode("ascii")
        ).decode("utf-8")
    except (InvalidToken, ValueError) as exc:
        raise SecretError("Cannot decrypt stored secret") from exc
