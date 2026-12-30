"""Passphrase-based encryption for instance backup archives.

The archive is encrypted with AES-256-GCM. The key is derived from the
passphrase with scrypt and a random per-archive salt. The passphrase is never
stored, logged or included in audit details.
"""

import base64
import hashlib
import json
import os
import struct

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"NMLBACKUP\x01"
HEADER_VERSION = 1
KDF_N = 2**15
KDF_R = 8
KDF_P = 1
KDF_MAXMEM = 64 * 1024 * 1024
SALT_SIZE = 16
NONCE_SIZE = 12


class BackupCryptoError(Exception):
    """Raised when an archive cannot be encrypted or decrypted safely."""


def _derive_key(passphrase: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    try:
        return hashlib.scrypt(
            passphrase.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            dklen=32,
            maxmem=KDF_MAXMEM,
        )
    except (ValueError, MemoryError) as exc:
        raise BackupCryptoError("Cannot derive backup key") from exc


def _build_aad(header_bytes: bytes) -> bytes:
    return MAGIC + struct.pack(">I", len(header_bytes)) + header_bytes


def encrypt_archive(payload: bytes, passphrase: str) -> bytes:
    salt = os.urandom(SALT_SIZE)
    nonce = os.urandom(NONCE_SIZE)
    key = _derive_key(passphrase, salt, KDF_N, KDF_R, KDF_P)
    header = {
        "version": HEADER_VERSION,
        "cipher": "aes-256-gcm",
        "kdf": "scrypt",
        "n": KDF_N,
        "r": KDF_R,
        "p": KDF_P,
        "salt": base64.b64encode(salt).decode("ascii"),
        "nonce": base64.b64encode(nonce).decode("ascii"),
    }
    header_bytes = json.dumps(
        header, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")
    aad = _build_aad(header_bytes)
    ciphertext = AESGCM(key).encrypt(nonce, payload, aad)
    return aad + ciphertext


def decrypt_archive(blob: bytes, passphrase: str) -> bytes:
    if not blob.startswith(MAGIC) or len(blob) < len(MAGIC) + 4:
        raise BackupCryptoError("Invalid backup header")
    offset = len(MAGIC)
    header_len = struct.unpack(">I", blob[offset : offset + 4])[0]
    offset += 4
    if header_len <= 0 or header_len > 4096 or len(blob) <= offset + header_len:
        raise BackupCryptoError("Invalid backup header")
    header_bytes = blob[offset : offset + header_len]
    ciphertext = blob[offset + header_len :]
    try:
        header = json.loads(header_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BackupCryptoError("Invalid backup header") from exc
    if (
        header.get("version") != HEADER_VERSION
        or header.get("cipher") != "aes-256-gcm"
        or header.get("kdf") != "scrypt"
        or header.get("n") != KDF_N
        or header.get("r") != KDF_R
        or header.get("p") != KDF_P
    ):
        raise BackupCryptoError("Unsupported backup format")
    try:
        salt = base64.b64decode(header["salt"], validate=True)
        nonce = base64.b64decode(header["nonce"], validate=True)
    except Exception as exc:  # noqa: BLE001
        raise BackupCryptoError("Invalid backup header") from exc
    if len(salt) != SALT_SIZE or len(nonce) != NONCE_SIZE:
        raise BackupCryptoError("Invalid backup header")
    key = _derive_key(passphrase, salt, KDF_N, KDF_R, KDF_P)
    aad = _build_aad(header_bytes)
    try:
        return AESGCM(key).decrypt(nonce, ciphertext, aad)
    except InvalidTag as exc:
        raise BackupCryptoError("Invalid passphrase or corrupted archive") from exc
