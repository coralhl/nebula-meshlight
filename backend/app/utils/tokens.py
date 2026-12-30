"""Opaque token generation and hashing helpers."""

import hashlib
import secrets


def generate_setup_key() -> str:
    """Generate a setup key in the documented nbsk_ format."""
    return f"nbsk_{secrets.token_urlsafe(32)}"


def generate_agent_token() -> str:
    """Generate an opaque agent authentication token."""
    return f"nbat_{secrets.token_urlsafe(32)}"


API_TOKEN_PREFIX = "nml_pat_"


def generate_api_token() -> str:
    """Generate a long-lived API token for MCP/automation clients."""
    return f"{API_TOKEN_PREFIX}{secrets.token_urlsafe(32)}"


def generate_invitation_token() -> str:
    """Generate a one-time invitation token."""
    return f"nbinv_{secrets.token_urlsafe(32)}"


def hash_token(token: str) -> str:
    """Return the SHA-256 hex digest used to store tokens."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
