"""TOTP and recovery-code helpers."""

import re
import secrets

import pyotp

from app.utils.tokens import hash_token

ISSUER_NAME = "Nebula Meshlight"
RECOVERY_CODE_COUNT = 10
RECOVERY_HEX_LENGTH = 16


def generate_totp_secret() -> str:
    return pyotp.random_base32()


def provisioning_uri(secret: str, username: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(
        name=username, issuer_name=ISSUER_NAME
    )


def verify_totp_code(secret: str, code: str) -> bool:
    normalized = re.sub(r"\s+", "", str(code or ""))
    if not re.fullmatch(r"\d{6}", normalized):
        return False
    try:
        return pyotp.TOTP(secret).verify(normalized, valid_window=1)
    except Exception:  # noqa: BLE001
        return False


def normalize_recovery_code(code: str) -> str:
    return re.sub(r"[^0-9a-f]", "", str(code or "").lower())


def generate_recovery_codes(count: int = RECOVERY_CODE_COUNT) -> list[str]:
    codes: list[str] = []
    for _ in range(count):
        raw = secrets.token_hex(RECOVERY_HEX_LENGTH // 2)
        codes.append("-".join(raw[index : index + 4] for index in range(0, len(raw), 4)))
    return codes


def hash_recovery_code(code: str) -> str:
    return hash_token(normalize_recovery_code(code))
