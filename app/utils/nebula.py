"""
Utility functions for interacting with Nebula VPN binary tools.

Provides wrappers for nebula-cert commands used for CA and certificate issuance.

Environment Variables:
- NEBULA_BIN: Path to nebula binary (default: "nebula")
- NEBULA_CERT_BIN: Path to nebula-cert binary (default: "nebula-cert")

Classes:
    NebulaError: Custom exception for Nebula command failures

Functions:
    ca_init: Create new CA certificates
    _run: Internal command execution wrapper
    valid_days_to_duration: Convert days to nebula-cert duration format
"""

# здесь будут вызовы nebula и nebula-cert
import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import List, Optional

from dotenv import load_dotenv

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
load_dotenv(_PROJECT_ROOT / ".env")


def _resolve_binary(env_name: str, default: str) -> str:
    raw = os.getenv(env_name, default)
    candidate = Path(raw)
    if not candidate.is_absolute():
        project_candidate = _PROJECT_ROOT / candidate
        if project_candidate.exists():
            return str(project_candidate)
    return raw


NEBULA_BIN = _resolve_binary("NEBULA_BIN", "nebula")
NEBULA_CERT_BIN = _resolve_binary("NEBULA_CERT_BIN", "nebula-cert")

# Values from environment/.env; DB settings may override them at runtime.
ENV_NEBULA_BIN = NEBULA_BIN
ENV_NEBULA_CERT_BIN = NEBULA_CERT_BIN


def apply_binary_overrides(
    nebula_bin: str | None, nebula_cert_bin: str | None
) -> None:
    """Apply DB-stored binary paths, falling back to .env values."""
    global NEBULA_BIN, NEBULA_CERT_BIN
    NEBULA_BIN = nebula_bin or ENV_NEBULA_BIN
    NEBULA_CERT_BIN = nebula_cert_bin or ENV_NEBULA_CERT_BIN


class NebulaError(Exception):
    """Custom exception for Nebula binary command failures.

    Raised when subprocess commands fail or return non-zero exit codes.
    """

    pass


def _run(
    cmd: List[str], input_data: Optional[bytes] = None, check: bool = True
) -> subprocess.CompletedProcess:
    """Execute subprocess command and handle errors.

    Args:
        cmd: List of command arguments
        input_data: Input data for command (optional)
        check: Raise exception on non-zero exit code

    Returns:
        CompletedProcess object with stdout and stderr

    Raises:
        NebulaError: If command fails
    """
    try:
        proc = subprocess.run(
            cmd,
            input=input_data,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=check,
        )
        return proc
    except subprocess.CalledProcessError as e:
        raise NebulaError(
            f"Command failed: {' '.join(cmd)}\\nSTDERR: {e.stderr.decode(errors='ignore')}"
        )


def valid_days_to_duration(days: int) -> str:
    """Convert days to nebula-cert duration format (hours).

    Args:
        days: Number of days

    Returns:
        Duration string in format "Xdh" (e.g., "8760h" for 365 days)

    Example:
        >>> valid_days_to_duration(365)
        '8760h'
        >>> valid_days_to_duration(730)
        '17520h'
    """
    hours = days * 24
    return f"{hours}h"


# -------- CA operations --------
def ca_init(name: str, duration_days: int) -> dict:
    """Create a new CA in memory and return its contents.

    Uses temporary files and deletes them after generation.

    Args:
        name: CA name
        duration_days: Certificate validity in days

    Returns:
        Dictionary with 'crt' and 'key' keys containing certificate content

    Raises:
        NebulaError: If certificate generation fails
    """
    def _new_output_path() -> str:
        fd, path = tempfile.mkstemp()
        os.close(fd)
        os.unlink(path)
        return path

    crt_path = _new_output_path()
    key_path = _new_output_path()

    try:
        cmd = [
            NEBULA_CERT_BIN,
            "ca",
            "-name",
            name,
            "-duration",
            valid_days_to_duration(duration_days),
            "-out-crt",
            crt_path,
            "-out-key",
            key_path,
        ]
        _run(cmd)

        with open(crt_path, "r") as f:
            crt_text = f.read()
        with open(key_path, "r") as f:
            key_text = f.read()

        return {"crt": crt_text, "key": key_text}

    finally:
        # удаляем временные файлы
        os.unlink(crt_path)
        os.unlink(key_path)


def sign_host_public_key(
    *,
    name: str,
    networks: str,
    public_key: str,
    duration_days: int,
    ca_crt: str,
    ca_key: str,
    groups: Optional[List[str]] = None,
    unsafe_networks: Optional[List[str]] = None,
) -> dict:
    """Sign a host certificate using an agent-provided public key.

    Args:
        name: Node name
        networks: Nebula network in CIDR form, for example ``10.50.0.2/16``
        public_key: Nebula public key content produced by the agent
        duration_days: Certificate validity in days
        ca_crt: CA certificate PEM content
        ca_key: CA private key content (decrypted)
        groups: Certificate groups (optional)
        unsafe_networks: Subnets the node is trusted to route (optional)

    Returns:
        Dictionary with ``crt`` key containing the signed certificate.

    Raises:
        NebulaError: If ``nebula-cert sign`` fails.
    """
    temp_files: list[str] = []

    def _temp_file(content: str) -> str:
        handle = tempfile.NamedTemporaryFile("w", delete=False)
        try:
            handle.write(content)
            handle.flush()
            temp_files.append(handle.name)
        finally:
            handle.close()
        return handle.name

    try:
        ca_crt_path = _temp_file(ca_crt)
        ca_key_path = _temp_file(ca_key)
        pub_path = _temp_file(public_key)

        host_crt_fd, host_crt_path = tempfile.mkstemp()
        os.close(host_crt_fd)
        os.unlink(host_crt_path)
        temp_files.append(host_crt_path)

        args = [
            NEBULA_CERT_BIN,
            "sign",
            "-name",
            name,
            "-in-pub",
            pub_path,
            "-networks",
            networks,
            "-duration",
            valid_days_to_duration(duration_days),
            "-ca-crt",
            ca_crt_path,
            "-ca-key",
            ca_key_path,
            "-out-crt",
            host_crt_path,
        ]
        if groups:
            args += ["-groups", ",".join(groups)]
        if unsafe_networks:
            args += ["-unsafe-networks", ",".join(unsafe_networks)]

        _run(args)

        with open(host_crt_path, "r") as f:
            host_crt = f.read()
        return {"crt": host_crt}
    finally:
        for path in temp_files:
            try:
                os.unlink(path)
            except FileNotFoundError:
                pass
