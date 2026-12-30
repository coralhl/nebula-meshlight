"""Common pydantic primitives and validators for the v1 API."""

import ipaddress
import re
from typing import ClassVar, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

T = TypeVar("T")

PEER_NAME_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,62}$")
GROUP_NAME_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,62}$")
DNS_LABEL_PATTERN = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
DNS_DOMAIN_PATTERN = re.compile(
    r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$"
)
HOST_PORT_PATTERN = re.compile(
    r"^(?:\[[0-9a-fA-F:]+\]|[a-zA-Z0-9](?:[a-zA-Z0-9.-]*[a-zA-Z0-9])?):(\d{1,5})$"
)
SHA256_STATE_HASH_PATTERN = re.compile(r"^sha256:[0-9a-f]{64}$")
SETUP_KEY_PATTERN = re.compile(r"^nbsk_[A-Za-z0-9_-]{16,128}$")


class SchemaModel(BaseModel):
    """Base model for request schemas.

    Rejects unknown fields and strips surrounding whitespace from strings.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ORMModel(BaseModel):
    """Base model for response schemas populated from SQLAlchemy objects."""

    model_config = ConfigDict(from_attributes=True)


class PatchModel(SchemaModel):
    """Base model for partial updates.

    Fields explicitly set to ``null`` must be listed in ``nullable_fields``.
    """

    nullable_fields: ClassVar[frozenset[str]] = frozenset()

    @model_validator(mode="after")
    def _validate_nulls(self) -> "PatchModel":
        for field_name in self.model_fields_set:
            if getattr(self, field_name) is None and field_name not in self.nullable_fields:
                raise ValueError(f"Field '{field_name}' cannot be null")
        return self


class Page(BaseModel, Generic[T]):
    """Standard paginated collection envelope."""

    items: list[T]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=200)
    offset: int = Field(ge=0)


def validate_ipv4(value: str) -> str:
    """Validate an IPv4 address and return it as a canonical string."""
    try:
        parsed = ipaddress.IPv4Address(value)
    except ValueError as exc:
        raise ValueError(f"Invalid IPv4 address: {value}") from exc
    return str(parsed)


def validate_ipv4_cidr(
    value: str,
    *,
    min_prefix: int = 0,
    max_prefix: int = 32,
    allow_default: bool = True,
) -> str:
    """Validate an IPv4 network in strict CIDR form."""
    try:
        network = ipaddress.IPv4Network(value, strict=True)
    except ValueError as exc:
        raise ValueError(f"Invalid IPv4 CIDR: {value}") from exc
    if not min_prefix <= network.prefixlen <= max_prefix:
        raise ValueError(
            f"CIDR prefix must be between /{min_prefix} and /{max_prefix}"
        )
    if not allow_default and network.prefixlen == 0:
        raise ValueError("Default route 0.0.0.0/0 is not allowed here")
    return str(network)


def validate_overlay_cidr(value: str) -> str:
    """Validate overlay network CIDR: IPv4, /8../29, strict network address."""
    return validate_ipv4_cidr(value, min_prefix=8, max_prefix=29)


def validate_peer_name(value: str) -> str:
    if not PEER_NAME_PATTERN.fullmatch(value):
        raise ValueError(
            "Peer name must match [a-zA-Z0-9][a-zA-Z0-9._-]{0,62}"
        )
    return value


def validate_group_name(value: str) -> str:
    if not GROUP_NAME_PATTERN.fullmatch(value):
        raise ValueError(
            "Group name must match [a-zA-Z0-9][a-zA-Z0-9_.-]{0,62}"
        )
    if value.lower() == "any":
        raise ValueError("Group name 'any' is reserved")
    return value


def validate_dns_label(value: str) -> str:
    if not DNS_LABEL_PATTERN.fullmatch(value):
        raise ValueError(
            "DNS label must match [a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?"
        )
    return value


def validate_dns_domain(value: str) -> str:
    if value != value.lower():
        raise ValueError("DNS domain must be lowercase")
    if not DNS_DOMAIN_PATTERN.fullmatch(value):
        raise ValueError("Invalid DNS domain")
    return value


def validate_host_port(value: str) -> str:
    """Validate a host:port endpoint (IPv6 must be bracketed)."""
    match = HOST_PORT_PATTERN.fullmatch(value)
    if not match:
        raise ValueError("Endpoint must be in host:port format")
    port = int(match.group(1))
    if not 1 <= port <= 65535:
        raise ValueError("Endpoint port must be between 1 and 65535")
    return value
