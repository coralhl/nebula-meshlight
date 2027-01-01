"""Agent API schemas and desired state."""

import math
import re
from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator, model_validator

from .updates import AgentUpdateInfo

from .common import (
    SETUP_KEY_PATTERN,
    SHA256_STATE_HASH_PATTERN,
    ORMModel,
    SchemaModel,
    validate_dns_domain,
    validate_host_port,
    validate_ipv4,
    validate_ipv4_cidr,
    validate_peer_name,
)


def _validate_state_hash(value: str) -> str:
    if not SHA256_STATE_HASH_PATTERN.fullmatch(value):
        raise ValueError("state hash must match sha256:<64 hex characters>")
    return value


class PeerStateInfo(SchemaModel):
    id: int
    network_id: int
    name: str
    ip: str

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        return validate_peer_name(value)

    @field_validator("ip")
    @classmethod
    def _validate_ip(cls, value: str) -> str:
        return validate_ipv4(value)


class DnsRecordState(SchemaModel):
    fqdn: str
    type: Literal["A"] = "A"
    value: str

    @field_validator("fqdn")
    @classmethod
    def _validate_fqdn(cls, value: str) -> str:
        return validate_dns_domain(value)

    @field_validator("value")
    @classmethod
    def _validate_value(cls, value: str) -> str:
        return validate_ipv4(value)


class DnsState(SchemaModel):
    role: Literal["server", "client", "disabled"]
    domain: str | None = None
    servers: list[str] = Field(default_factory=list)
    listen: str | None = None
    records: list[DnsRecordState] = Field(default_factory=list)

    @field_validator("domain")
    @classmethod
    def _validate_domain(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_dns_domain(value)

    @field_validator("servers")
    @classmethod
    def _validate_servers(cls, value: list[str]) -> list[str]:
        return [validate_ipv4(server) for server in value]


class ResolverState(SchemaModel):
    mechanism: Literal["systemd-resolved"] = "systemd-resolved"
    domain: str
    servers: list[str]

    @field_validator("domain")
    @classmethod
    def _validate_domain(cls, value: str) -> str:
        return validate_dns_domain(value)

    @field_validator("servers")
    @classmethod
    def _validate_servers(cls, value: list[str]) -> list[str]:
        return [validate_ipv4(server) for server in value]


class GatewayState(SchemaModel):
    enabled: bool = False
    routes: list[str] = Field(default_factory=list)
    overlay_cidr: str | None = None

    @field_validator("routes")
    @classmethod
    def _validate_routes(cls, value: list[str]) -> list[str]:
        return [validate_ipv4_cidr(route, min_prefix=0, max_prefix=32) for route in value]

    @field_validator("overlay_cidr")
    @classmethod
    def _validate_overlay(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_ipv4_cidr(value, min_prefix=8, max_prefix=29)


class ExitNodeState(SchemaModel):
    enabled: bool = False
    via: str | None = None
    exclude: list[str] = Field(default_factory=list)

    @field_validator("via")
    @classmethod
    def _validate_via(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_ipv4(value)

    @field_validator("exclude")
    @classmethod
    def _validate_exclude(cls, value: list[str]) -> list[str]:
        return [validate_host_port(endpoint) for endpoint in value]


class OsState(SchemaModel):
    resolver: ResolverState | None = None
    gateway: GatewayState = Field(default_factory=GatewayState)
    exit_node: ExitNodeState = Field(default_factory=ExitNodeState)


class ProbeTargetState(SchemaModel):
    peer_id: int = Field(ge=1)
    ip: str


class AgentStateResponse(ORMModel):
    state_version: int = Field(ge=0)
    state_hash: str
    peer: PeerStateInfo
    nebula_config: str
    cert: str
    ca_crt: str
    probe_targets: list[ProbeTargetState] = Field(default_factory=list)
    dns: DnsState
    os: OsState

    @field_validator("state_hash")
    @classmethod
    def _validate_hash(cls, value: str) -> str:
        return _validate_state_hash(value)


PlatformOS = Literal["linux", "windows"]
ARCH_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{1,32}$")


def _validate_platform_arch(value: str | None) -> str | None:
    if value is None:
        return None
    if not ARCH_PATTERN.fullmatch(value):
        raise ValueError("arch must be a short platform identifier")
    return value


class EnrollRequest(SchemaModel):
    setup_key: str
    name: str = Field(min_length=1, max_length=63)
    hostname: str = Field(min_length=1, max_length=253)
    public_key: str = Field(min_length=1, max_length=1024)
    os: PlatformOS
    arch: str | None = Field(default=None, max_length=32)
    os_version: str | None = Field(default=None, max_length=128)
    kernel_version: str | None = Field(default=None, max_length=128)
    agent_version: str = Field(min_length=1, max_length=64)

    @field_validator("arch")
    @classmethod
    def _validate_arch(cls, value: str | None) -> str | None:
        return _validate_platform_arch(value)

    @field_validator("setup_key")
    @classmethod
    def _validate_setup_key(cls, value: str) -> str:
        if not SETUP_KEY_PATTERN.fullmatch(value):
            raise ValueError("Invalid setup key format")
        return value

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        return validate_peer_name(value)


class EnrollResponse(SchemaModel):
    peer_id: int
    network_id: int
    agent_token: str
    state: AgentStateResponse


class HeartbeatRequest(SchemaModel):
    applied_state_version: int = Field(ge=0)
    applied_state_hash: str
    agent_version: str = Field(min_length=1, max_length=64)
    hostname: str = Field(min_length=1, max_length=253)
    os: PlatformOS | None = None
    arch: str | None = Field(default=None, max_length=32)
    os_version: str | None = Field(default=None, max_length=128)
    kernel_version: str | None = Field(default=None, max_length=128)
    status: Literal["ok", "applying", "error", "degraded"]
    last_error: str | None = Field(default=None, max_length=2000)
    telemetry: dict[str, float] | None = None
    logs: list[str] | None = Field(default=None, max_length=100)
    drift_detected: bool | None = None
    drift_files: list[str] | None = Field(default=None, max_length=20)
    checkin_interval_seconds: int | None = Field(
        default=None, ge=1, le=3600
    )
    peer_reachability: dict[str, bool] | None = Field(
        default=None, max_length=500
    )

    @field_validator("arch")
    @classmethod
    def _validate_arch(cls, value: str | None) -> str | None:
        return _validate_platform_arch(value)

    @field_validator("peer_reachability")
    @classmethod
    def _validate_peer_reachability(
        cls, value: dict[str, bool] | None
    ) -> dict[str, bool] | None:
        if value is None:
            return None
        for key in value:
            if not re.fullmatch(r"[1-9][0-9]*", key):
                raise ValueError("peer_reachability keys must be peer IDs")
        return value

    @field_validator("drift_files")
    @classmethod
    def _validate_drift_files(
        cls, value: list[str] | None
    ) -> list[str] | None:
        if value is None:
            return None
        for name in value:
            if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", name):
                raise ValueError("drift file name must be a simple basename")
        return value

    @field_validator("logs")
    @classmethod
    def _validate_logs(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        for line in value:
            if len(line) > 1000:
                raise ValueError("log line cannot exceed 1000 characters")
        return value

    @field_validator("applied_state_hash")
    @classmethod
    def _validate_hash(cls, value: str) -> str:
        return _validate_state_hash(value)

    @field_validator("telemetry")
    @classmethod
    def _validate_telemetry(
        cls, value: dict[str, float] | None
    ) -> dict[str, float] | None:
        if value is None:
            return None
        if len(value) > 32:
            raise ValueError("telemetry cannot contain more than 32 keys")
        for key, number in value.items():
            if not key or len(key) > 64:
                raise ValueError("telemetry keys must be 1..64 characters")
            if not math.isfinite(number):
                raise ValueError("telemetry values must be finite numbers")
        return value


class HeartbeatResponse(SchemaModel):
    state_version: int = Field(ge=0)
    state_hash: str
    has_update: bool
    next_poll_seconds: int = Field(default=15, ge=1, le=3600)
    agent_update: AgentUpdateInfo | None = None

    @field_validator("state_hash")
    @classmethod
    def _validate_hash(cls, value: str) -> str:
        return _validate_state_hash(value)


class AgentNetworkInfo(SchemaModel):
    id: int
    name: str
    cidr: str
    online: int
    total: int


class AgentCertificateInfo(SchemaModel):
    status: str
    presence: str
    valid_until: datetime | None = None
    cert_renew_at: datetime | None = None
    last_seen: datetime | None = None


class AgentVersionsInfo(SchemaModel):
    nebula_installed: str | None = None
    nebula_latest: str | None = None
    nebula_update_available: bool = False
    agent_installed: str | None = None
    agent_latest: str | None = None
    agent_update_available: bool = False
    peer_status: str | None = None


class AgentInfoResponse(SchemaModel):
    network: AgentNetworkInfo
    certificate: AgentCertificateInfo
    versions: AgentVersionsInfo


class StatusOk(SchemaModel):
    status: Literal["ok"] = "ok"


__all__ = [
    "AgentCertificateInfo",
    "AgentInfoResponse",
    "AgentNetworkInfo",
    "AgentStateResponse",
    "AgentVersionsInfo",
    "DnsRecordState",
    "DnsState",
    "EnrollRequest",
    "EnrollResponse",
    "ExitNodeState",
    "GatewayState",
    "HeartbeatRequest",
    "HeartbeatResponse",
    "OsState",
    "PeerStateInfo",
    "ProbeTargetState",
    "ResolverState",
]
