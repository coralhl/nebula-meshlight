"""Peer schemas."""

from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator

from .common import (
    ORMModel,
    PatchModel,
    SchemaModel,
    validate_dns_label,
    validate_host_port,
    validate_peer_name,
)

PeerStatus = Literal["pending", "active", "disabled", "revoked"]
AgentStatus = Literal["ok", "applying", "error", "degraded"]
Presence = Literal["active", "idle", "offline", "re-enroll", "unknown"]
AgentState = Literal["active", "idle", "offline", "re-enroll", "unknown", "error", "degraded"]
HostState = Literal["reachable", "unreachable", "unknown"]


class PeerOut(ORMModel):
    id: int
    network_id: int
    name: str
    ip: str
    dns_name: str
    public_key: str
    group_ids: list[int]
    is_lighthouse: bool
    is_relay: bool
    lighthouse_endpoint: str | None
    status: PeerStatus
    last_seen: datetime | None
    online: bool
    presence: Presence
    agent_state: AgentState
    host_state: HostState
    checkin_interval_seconds: int | None
    lighthouse_reachable: bool | None
    lighthouse_checked_at: datetime | None
    agent_status: AgentStatus | None
    last_error: str | None
    drift_detected: bool
    drift_files: list[str] | None
    last_drift_at: datetime | None
    agent_version: str | None
    hostname: str | None
    os: str | None
    arch: str | None
    os_version: str | None
    kernel_version: str | None
    cert_fingerprint: str | None
    valid_until: datetime | None
    cert_renew_at: datetime | None
    applied_state_version: int | None
    applied_state_hash: str | None
    created_at: datetime
    updated_at: datetime


class PeerUpdate(PatchModel):
    nullable_fields = frozenset({"lighthouse_endpoint"})

    name: str | None = Field(default=None, min_length=1, max_length=63)
    dns_name: str | None = None
    group_ids: list[int] | None = None
    is_lighthouse: bool | None = None
    is_relay: bool | None = None
    lighthouse_endpoint: str | None = None
    # Immutable field is accepted here so the service can return 400 immutable_field.
    status: str | None = None

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_peer_name(value)

    @field_validator("dns_name")
    @classmethod
    def _validate_dns_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_dns_label(value)

    @field_validator("group_ids")
    @classmethod
    def _validate_group_ids(cls, value: list[int] | None) -> list[int] | None:
        if value is None:
            return None
        if any(group_id < 1 for group_id in value):
            raise ValueError("group_ids must contain positive integers")
        return sorted(set(value))

    @field_validator("lighthouse_endpoint")
    @classmethod
    def _validate_endpoint(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_host_port(value)


class NetworkStatusPeerCounts(SchemaModel):
    total: int = Field(ge=0)
    online: int = Field(ge=0)
    offline: int = Field(ge=0)
    by_presence: dict[str, int] = Field(default_factory=dict)
    by_os: dict[str, int] = Field(default_factory=dict)


class LighthouseStatus(SchemaModel):
    peer_id: int
    name: str
    online: bool
    presence: Presence
    endpoint: str


class RelayStatus(SchemaModel):
    peer_id: int
    name: str
    online: bool
    presence: Presence


class DnsStatus(SchemaModel):
    domain: str | None
    servers: list[str]


class NetworkStatus(SchemaModel):
    network_id: int
    state_version: int
    peers: NetworkStatusPeerCounts
    lighthouses: list[LighthouseStatus]
    relays: list[RelayStatus]
    dns: DnsStatus


class PeerTokenOut(SchemaModel):
    agent_token: str


class PeerLogsOut(SchemaModel):
    peer_id: int
    lines: list[str]


# Re-export validators used by agent/response schemas.
__all__ = [
    "AgentStatus",
    "DnsStatus",
    "LighthouseStatus",
    "NetworkStatus",
    "NetworkStatusPeerCounts",
    "PeerLogsOut",
    "PeerOut",
    "PeerStatus",
    "PeerTokenOut",
    "PeerUpdate",
    "Presence",
    "RelayStatus",
]
