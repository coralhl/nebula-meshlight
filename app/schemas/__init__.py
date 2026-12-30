"""Pydantic schemas for the v1 admin API and agent API."""

from .agent import (
    AgentStateResponse,
    DnsRecordState,
    DnsState,
    EnrollRequest,
    EnrollResponse,
    ExitNodeState,
    GatewayState,
    HeartbeatRequest,
    HeartbeatResponse,
    OsState,
    PeerStateInfo,
    ResolverState,
)
from .auth import LoginResponse, UserOut
from .audit import AuditEventOut, AuditEventPage
from .ca import CACreate, CAOut
from .common import Page, PatchModel, ORMModel, SchemaModel
from .dns import DnsRecordCreate, DnsRecordOut, DnsRecordUpdate
from .group import GroupCreate, GroupOut, GroupUpdate
from .network import NetworkCreate, NetworkOut, NetworkUpdate
from .peer import (
    AgentStatus,
    DnsStatus,
    LighthouseStatus,
    NetworkStatus,
    NetworkStatusPeerCounts,
    PeerLogsOut,
    PeerOut,
    PeerStatus,
    PeerTokenOut,
    PeerUpdate,
    RelayStatus,
)
from .policy import PolicyCreate, PolicyOut, PolicyProto, PolicyUpdate, normalize_ports
from .resource import (
    ResourceCreate,
    ResourceGroupCreate,
    ResourceGroupOut,
    ResourceGroupUpdate,
    ResourceKind,
    ResourceOut,
    ResourceUpdate,
)
from .route import RouteCreate, RouteKind, RouteOut, RouteUpdate
from .settings import SystemSettingsOut, SystemSettingsUpdate
from .setup import SetupAdminCreate, SetupStatus
from .setup_key import SetupKeyCreate, SetupKeyOut, SetupKeyPurgeOut, SetupKeySecretOut
from .updates import AgentUpdateInfo

__all__ = [
    "AgentStateResponse",
    "AuditEventOut",
    "AuditEventPage",
    "AgentStatus",
    "AgentUpdateInfo",
    "CACreate",
    "CAOut",
    "DnsRecordCreate",
    "DnsRecordOut",
    "DnsRecordState",
    "DnsRecordUpdate",
    "DnsState",
    "DnsStatus",
    "EnrollRequest",
    "EnrollResponse",
    "ExitNodeState",
    "GatewayState",
    "GroupCreate",
    "GroupOut",
    "GroupUpdate",
    "HeartbeatRequest",
    "HeartbeatResponse",
    "LighthouseStatus",
    "LoginResponse",
    "NetworkCreate",
    "NetworkOut",
    "NetworkStatus",
    "NetworkStatusPeerCounts",
    "NetworkUpdate",
    "ORMModel",
    "OsState",
    "Page",
    "PatchModel",
    "PeerLogsOut",
    "PeerOut",
    "PeerStateInfo",
    "PeerStatus",
    "PeerTokenOut",
    "PeerUpdate",
    "PolicyCreate",
    "PolicyOut",
    "PolicyProto",
    "PolicyUpdate",
    "RelayStatus",
    "ResolverState",
    "ResourceCreate",
    "ResourceGroupCreate",
    "ResourceGroupOut",
    "ResourceGroupUpdate",
    "ResourceKind",
    "ResourceOut",
    "ResourceUpdate",
    "RouteCreate",
    "RouteKind",
    "RouteOut",
    "RouteUpdate",
    "SchemaModel",
    "SetupAdminCreate",
    "SetupKeyCreate",
    "SetupKeyOut",
    "SetupKeyPurgeOut",
    "SetupKeySecretOut",
    "SetupStatus",
    "SystemSettingsOut",
    "SystemSettingsUpdate",
    "UserOut",
    "normalize_ports",
]
