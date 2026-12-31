"""Policy schemas and port normalization."""

import re
from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator, model_validator

from .common import ORMModel, PatchModel, SchemaModel

PolicyProto = Literal["any", "tcp", "udp", "icmp"]
PolicyDestinationType = Literal["peer_group", "resource", "resource_group"]

PORT_ENTRY_PATTERN = re.compile(r"^(\d{1,5})(?:-(\d{1,5}))?$")


def _parse_port_entry(entry: str) -> tuple[int, int]:
    match = PORT_ENTRY_PATTERN.fullmatch(entry)
    if not match:
        raise ValueError(f"Invalid port entry: {entry}")
    start = int(match.group(1))
    end = int(match.group(2)) if match.group(2) is not None else start
    if not 1 <= start <= 65535 or not 1 <= end <= 65535:
        raise ValueError("Port must be between 1 and 65535")
    if start > end:
        raise ValueError(f"Port range start is greater than end: {entry}")
    return start, end


def _validate_port_entry_syntax(entry: str) -> str:
    if entry == "any":
        return entry
    _parse_port_entry(entry)
    return entry


def normalize_ports(proto: PolicyProto, ports: list[str]) -> list[str]:
    """Validate ports against the protocol and return canonical sorted ranges."""
    if proto == "any":
        if ports != ["any"]:
            raise ValueError("proto 'any' requires ports=['any']")
        return ["any"]

    if proto == "icmp":
        if not ports or ports == ["any"]:
            return []
        raise ValueError("proto 'icmp' requires ports=[] or ports=['any']")

    if not ports:
        raise ValueError(f"proto '{proto}' requires at least one port")

    intervals: list[tuple[int, int]] = []
    for entry in ports:
        if entry == "any":
            raise ValueError(f"proto '{proto}' requires explicit ports")
        intervals.append(_parse_port_entry(entry))

    intervals.sort()
    merged: list[list[int]] = []
    for start, end in intervals:
        if merged and start <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])

    return [
        str(start) if start == end else f"{start}-{end}"
        for start, end in merged
    ]


class PolicyCreate(SchemaModel):
    name: str = Field(min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=255)
    enabled: bool = True
    source_group_id: int | None = Field(default=None, ge=1)
    destination_type: PolicyDestinationType = "peer_group"
    dest_group_id: int | None = Field(default=None, ge=1)
    resource_id: int | None = Field(default=None, ge=1)
    resource_group_id: int | None = Field(default=None, ge=1)
    proto: PolicyProto
    ports: list[str]

    @field_validator("ports")
    @classmethod
    def _validate_ports_syntax(cls, value: list[str]) -> list[str]:
        return [_validate_port_entry_syntax(entry) for entry in value]

    @model_validator(mode="after")
    def _normalize(self) -> "PolicyCreate":
        self.ports = normalize_ports(self.proto, self.ports)
        if self.destination_type == "peer_group":
            if self.resource_id is not None or self.resource_group_id is not None:
                raise ValueError(
                    "resource fields are only allowed for resource destinations"
                )
        elif self.destination_type == "resource":
            if (
                self.resource_id is None
                or self.dest_group_id is not None
                or self.resource_group_id is not None
            ):
                raise ValueError(
                    "resource destination requires resource_id and no dest_group_id/resource_group_id"
                )
        else:
            if (
                self.resource_group_id is None
                or self.dest_group_id is not None
                or self.resource_id is not None
            ):
                raise ValueError(
                    "resource_group destination requires resource_group_id and no dest_group_id/resource_id"
                )
        return self


class PolicyUpdate(PatchModel):
    nullable_fields = frozenset(
        {
            "description",
            "source_group_id",
            "dest_group_id",
            "resource_id",
            "resource_group_id",
        }
    )

    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=255)
    enabled: bool | None = None
    source_group_id: int | None = Field(default=None, ge=1)
    destination_type: PolicyDestinationType | None = None
    dest_group_id: int | None = Field(default=None, ge=1)
    resource_id: int | None = Field(default=None, ge=1)
    resource_group_id: int | None = Field(default=None, ge=1)
    proto: PolicyProto | None = None
    ports: list[str] | None = None

    @field_validator("ports")
    @classmethod
    def _validate_ports_syntax(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return [_validate_port_entry_syntax(entry) for entry in value]

    @model_validator(mode="after")
    def _normalize(self) -> "PolicyUpdate":
        if self.proto is not None and self.ports is not None:
            self.ports = normalize_ports(self.proto, self.ports)
        return self


class PolicyOut(ORMModel):
    id: int
    network_id: int
    name: str
    description: str | None
    enabled: bool
    source_group_id: int | None
    destination_type: PolicyDestinationType
    dest_group_id: int | None
    resource_id: int | None
    resource_group_id: int | None
    proto: PolicyProto
    ports: list[str]
    created_at: datetime
    updated_at: datetime


class PolicyPreviewRequest(SchemaModel):
    mode: Literal["create", "update", "delete"]
    policy_id: int | None = Field(default=None, ge=1)
    policy: PolicyCreate | None = None

    @model_validator(mode="after")
    def _validate_mode_requirements(self) -> "PolicyPreviewRequest":
        if self.mode in ("create", "update") and self.policy is None:
            raise ValueError(f"policy is required for mode '{self.mode}'")
        if self.mode in ("update", "delete") and self.policy_id is None:
            raise ValueError(f"policy_id is required for mode '{self.mode}'")
        return self


class PolicyPreviewPeerOut(SchemaModel):
    id: int
    name: str
    ip: str


class PolicyPreviewResourceOut(SchemaModel):
    id: int
    name: str
    value: str


class PolicyPreviewLinkOut(SchemaModel):
    source_peer_id: int
    source_peer_name: str
    target_type: Literal["peer", "resource"]
    target_id: int
    target_name: str
    via_peer_id: int | None = None
    proto: str
    ports: list[str]


class PolicyPreviewOut(SchemaModel):
    mode: Literal["create", "update", "delete"]
    source_label: str
    destination_label: str
    affected_peers: list[PolicyPreviewPeerOut]
    resources: list[PolicyPreviewResourceOut]
    added_links: list[PolicyPreviewLinkOut]
    removed_links: list[PolicyPreviewLinkOut]
    total_links_after: int
