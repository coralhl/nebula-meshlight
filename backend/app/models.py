"""SQLAlchemy ORM models for Nebula Meshlight API (v1 schema)."""

from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from .database import Base


def utcnow() -> datetime:
    """Return the current timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


class CA(Base):
    """Certificate Authority for a Nebula network.

    Stores the CA certificate and private key. The private key is never exposed
    through the API.
    """

    __tablename__ = "ca"

    id = Column(Integer, primary_key=True)
    name = Column(String, unique=True, nullable=False)
    crt = Column(Text, nullable=False)
    key_encrypted = Column("key", Text, nullable=False)
    fingerprint = Column(String, nullable=True)
    valid_until = Column(DateTime, nullable=True)
    created_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    nodes = relationship("Node", back_populates="ca")
    networks = relationship("Network", back_populates="ca")


class Network(Base):
    """Overlay network managed by the control plane."""

    __tablename__ = "networks"
    __table_args__ = (UniqueConstraint("name", name="uq_networks_name"),)

    id = Column(Integer, primary_key=True)
    name = Column(String(64), nullable=False)
    cidr = Column(String(43), nullable=False)
    ca_id = Column(Integer, ForeignKey("ca.id"), nullable=False)
    dns_domain = Column(String(253), nullable=True)
    state_version = Column(Integer, nullable=False, default=1)
    created_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    ca = relationship("CA", back_populates="networks")
    peers = relationship("Node", back_populates="network")
    groups = relationship("Group", back_populates="network")
    setup_keys = relationship("SetupKey", back_populates="network")
    policies = relationship("Policy", back_populates="network")
    routes = relationship("Route", back_populates="network")
    dns_records = relationship("DnsRecord", back_populates="network")
    resources = relationship("Resource", back_populates="network")
    resource_groups = relationship("ResourceGroup", back_populates="network")
    user_permissions = relationship(
        "UserNetworkPermission",
        back_populates="network",
        cascade="all, delete-orphan",
    )
    cert_blocklist = relationship(
        "PeerCertBlocklist",
        back_populates="network",
        cascade="all, delete-orphan",
    )


class PeerCertBlocklist(Base):
    """Fingerprints of revoked peers kept after permanent peer deletion."""

    __tablename__ = "peer_cert_blocklist"
    __table_args__ = (
        UniqueConstraint(
            "network_id",
            "fingerprint",
            name="uq_peer_cert_blocklist_network_fingerprint",
        ),
    )

    id = Column(Integer, primary_key=True)
    network_id = Column(
        Integer,
        ForeignKey("networks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    fingerprint = Column(String, nullable=False)
    created_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    network = relationship("Network", back_populates="cert_blocklist")


class Node(Base):
    """Managed peer (legacy nodes are kept with nullable network_id)."""

    __tablename__ = "nodes"
    __table_args__ = (
        UniqueConstraint("network_id", "name", name="uq_nodes_network_name"),
        UniqueConstraint("network_id", "ip", name="uq_nodes_network_ip"),
        UniqueConstraint(
            "network_id", "dns_name", name="uq_nodes_network_dns_name"
        ),
        UniqueConstraint(
            "agent_token_hash", name="uq_nodes_agent_token_hash"
        ),
    )

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    ip = Column(String, nullable=False)
    cert = Column(Text, nullable=True)
    valid_until = Column(DateTime, nullable=True)
    ca_id = Column(Integer, ForeignKey("ca.id"), nullable=True)

    network_id = Column(
        Integer, ForeignKey("networks.id"), nullable=True, index=True
    )
    public_key = Column(Text, nullable=True)
    dns_name = Column(String(63), nullable=True)
    is_lighthouse = Column(Boolean, nullable=False, default=False)
    is_relay = Column(Boolean, nullable=False, default=False)
    lighthouse_endpoint = Column(String, nullable=True)
    cert_fingerprint = Column(String, nullable=True)
    cert_renew_at = Column(
        DateTime(timezone=True), nullable=True, index=True
    )
    agent_token_hash = Column(String, nullable=True)
    status = Column(String, nullable=False, default="pending")
    last_seen = Column(DateTime(timezone=True), nullable=True)
    checkin_interval_seconds = Column(Integer, nullable=True)
    lighthouse_reachable = Column(Boolean, nullable=True)
    lighthouse_checked_at = Column(DateTime(timezone=True), nullable=True)
    applied_state_hash = Column(String, nullable=True)
    applied_state_version = Column(Integer, nullable=True)
    agent_version = Column(String, nullable=True)
    hostname = Column(String, nullable=True)
    os = Column(String(16), nullable=True)
    arch = Column(String(32), nullable=True)
    os_version = Column(String(128), nullable=True)
    kernel_version = Column(String(128), nullable=True)
    agent_status = Column(String, nullable=True)
    last_error = Column(Text, nullable=True)
    drift_detected = Column(Boolean, nullable=False, default=False)
    drift_files = Column(JSON, nullable=True)
    last_drift_at = Column(DateTime(timezone=True), nullable=True)
    agent_logs = Column(JSON, nullable=True)
    created_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    ca = relationship("CA", back_populates="nodes")
    network = relationship("Network", back_populates="peers")
    groups = relationship(
        "Group", secondary="node_groups", back_populates="peers"
    )

    @property
    def group_ids(self) -> list[int]:
        return sorted(group.id for group in self.groups)

    @property
    def presence(self) -> str:
        from app.utils.presence import presence_state

        return presence_state(
            self.last_seen,
            self.checkin_interval_seconds,
            self.lighthouse_reachable,
            self.lighthouse_checked_at,
        )

    @property
    def online(self) -> bool:
        return self.presence == "active"

    @property
    def agent_state(self) -> str:
        """Agent liveness from heartbeat only (does not imply overlay reachability)."""
        from app.utils.presence import presence_state

        state = presence_state(self.last_seen, self.checkin_interval_seconds)
        if state == "active":
            if self.agent_status == "error":
                return "error"
            if self.agent_status == "degraded":
                return "degraded"
        return state

    @property
    def host_state(self) -> str:
        """Overlay reachability of the host from fresh lighthouse probes."""
        from app.utils.presence import lighthouse_report_fresh

        if self.lighthouse_reachable is None or self.lighthouse_checked_at is None:
            return "unknown"
        if not lighthouse_report_fresh(
            self.lighthouse_checked_at, self.checkin_interval_seconds
        ):
            return "unknown"
        return "reachable" if self.lighthouse_reachable else "unreachable"


class Group(Base):
    """Peer group used by policies, routes and setup keys."""

    __tablename__ = "groups"
    __table_args__ = (
        UniqueConstraint("network_id", "name", name="uq_groups_network_name"),
    )

    id = Column(Integer, primary_key=True)
    network_id = Column(
        Integer, ForeignKey("networks.id"), nullable=False, index=True
    )
    name = Column(String(63), nullable=False)
    description = Column(String(255), nullable=True)
    created_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    network = relationship("Network", back_populates="groups")
    peers = relationship(
        "Node", secondary="node_groups", back_populates="groups"
    )

    @property
    def peer_count(self) -> int:
        return sum(1 for peer in self.peers if peer.status != "revoked")


class NodeGroup(Base):
    """Many-to-many association between peers and groups."""

    __tablename__ = "node_groups"

    node_id = Column(
        Integer,
        ForeignKey("nodes.id", ondelete="CASCADE"),
        primary_key=True,
    )
    group_id = Column(
        Integer,
        ForeignKey("groups.id", ondelete="CASCADE"),
        primary_key=True,
    )


class SetupKey(Base):
    """One-time or reusable key used by agents during enrollment."""

    __tablename__ = "setup_keys"
    __table_args__ = (
        UniqueConstraint(
            "network_id", "name", name="uq_setup_keys_network_name"
        ),
    )

    id = Column(Integer, primary_key=True)
    network_id = Column(
        Integer, ForeignKey("networks.id"), nullable=False, index=True
    )
    name = Column(String(128), nullable=False)
    key_hash = Column(String, unique=True, nullable=False)
    default_group_id = Column(
        Integer, ForeignKey("groups.id"), nullable=True
    )
    reusable = Column(Boolean, nullable=False, default=False)
    max_uses = Column(Integer, nullable=True)
    uses = Column(Integer, nullable=False, default=0)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    network = relationship("Network", back_populates="setup_keys")
    default_group = relationship("Group", foreign_keys=[default_group_id])
    created_by = relationship("User", foreign_keys=[created_by_id])


class Policy(Base):
    """Directional access policy between peer groups."""

    __tablename__ = "policies"
    __table_args__ = (
        UniqueConstraint("network_id", "name", name="uq_policies_network_name"),
    )

    id = Column(Integer, primary_key=True)
    network_id = Column(
        Integer, ForeignKey("networks.id"), nullable=False, index=True
    )
    name = Column(String(128), nullable=False)
    description = Column(String(255), nullable=True)
    enabled = Column(Boolean, nullable=False, default=True)
    source_group_id = Column(
        Integer, ForeignKey("groups.id"), nullable=True
    )
    dest_group_id = Column(Integer, ForeignKey("groups.id"), nullable=True)
    destination_type = Column(
        String(16), nullable=False, default="peer_group"
    )
    resource_id = Column(Integer, ForeignKey("resources.id"), nullable=True)
    resource_group_id = Column(
        Integer, ForeignKey("resource_groups.id"), nullable=True
    )
    proto = Column(String(16), nullable=False)
    ports = Column(JSON, nullable=False, default=list)
    created_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    network = relationship("Network", back_populates="policies")
    source_group = relationship("Group", foreign_keys=[source_group_id])
    dest_group = relationship("Group", foreign_keys=[dest_group_id])
    resource = relationship("Resource", foreign_keys=[resource_id])
    resource_group = relationship(
        "ResourceGroup", foreign_keys=[resource_group_id]
    )


class ResourceGroup(Base):
    """Group of resources for access policies."""

    __tablename__ = "resource_groups"
    __table_args__ = (
        UniqueConstraint(
            "network_id", "name", name="uq_resource_groups_network_name"
        ),
    )

    id = Column(Integer, primary_key=True)
    network_id = Column(
        Integer, ForeignKey("networks.id"), nullable=False, index=True
    )
    name = Column(String(63), nullable=False)
    description = Column(String(255), nullable=True)
    created_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    network = relationship("Network", back_populates="resource_groups")
    resources = relationship(
        "Resource",
        secondary="resource_group_members",
        back_populates="resource_groups",
    )

    @property
    def resource_count(self) -> int:
        return len(self.resources)


class Resource(Base):
    """Subnet or single IP reachable behind a routing peer."""

    __tablename__ = "resources"
    __table_args__ = (
        UniqueConstraint("network_id", "name", name="uq_resources_network_name"),
    )

    id = Column(Integer, primary_key=True)
    network_id = Column(
        Integer, ForeignKey("networks.id"), nullable=False, index=True
    )
    name = Column(String(128), nullable=False)
    description = Column(String(255), nullable=True)
    kind = Column(String(16), nullable=False)
    value = Column(String(43), nullable=False)
    via_peer_id = Column(
        Integer, ForeignKey("nodes.id"), nullable=False
    )
    enabled = Column(Boolean, nullable=False, default=True)
    created_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    network = relationship("Network", back_populates="resources")
    via_peer = relationship("Node", foreign_keys=[via_peer_id])
    resource_groups = relationship(
        "ResourceGroup",
        secondary="resource_group_members",
        back_populates="resources",
    )

    @property
    def resource_group_ids(self) -> list[int]:
        return sorted(group.id for group in self.resource_groups)


class ResourceGroupMember(Base):
    """Many-to-many association between resources and resource groups."""

    __tablename__ = "resource_group_members"

    resource_id = Column(
        Integer,
        ForeignKey("resources.id", ondelete="CASCADE"),
        primary_key=True,
    )
    resource_group_id = Column(
        Integer,
        ForeignKey("resource_groups.id", ondelete="CASCADE"),
        primary_key=True,
    )


class Route(Base):
    """Subnet or exit route advertised through a gateway peer."""

    __tablename__ = "routes"
    __table_args__ = (
        UniqueConstraint("network_id", "name", name="uq_routes_network_name"),
    )

    id = Column(Integer, primary_key=True)
    network_id = Column(
        Integer, ForeignKey("networks.id"), nullable=False, index=True
    )
    name = Column(String(128), nullable=False)
    description = Column(String(255), nullable=True)
    kind = Column(String(16), nullable=False)
    cidr = Column(String(43), nullable=True)
    via_peer_id = Column(Integer, ForeignKey("nodes.id"), nullable=False)
    enabled = Column(Boolean, nullable=False, default=True)
    created_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    network = relationship("Network", back_populates="routes")
    via_peer = relationship("Node", foreign_keys=[via_peer_id])
    groups = relationship("Group", secondary="route_groups")

    @property
    def group_ids(self) -> list[int]:
        return sorted(group.id for group in self.groups)


class RouteGroup(Base):
    """Many-to-many association between routes and distribution groups."""

    __tablename__ = "route_groups"

    route_id = Column(
        Integer,
        ForeignKey("routes.id", ondelete="CASCADE"),
        primary_key=True,
    )
    group_id = Column(
        Integer,
        ForeignKey("groups.id", ondelete="CASCADE"),
        primary_key=True,
    )


class DnsRecord(Base):
    """Custom DNS record or alias inside a network DNS domain."""

    __tablename__ = "dns_records"
    __table_args__ = (
        UniqueConstraint(
            "network_id", "name", name="uq_dns_records_network_name"
        ),
    )

    id = Column(Integer, primary_key=True)
    network_id = Column(
        Integer, ForeignKey("networks.id"), nullable=False, index=True
    )
    name = Column(String(63), nullable=False)
    peer_id = Column(Integer, ForeignKey("nodes.id"), nullable=True)
    value = Column(String(45), nullable=True)
    description = Column(String(255), nullable=True)
    created_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    network = relationship("Network", back_populates="dns_records")
    peer = relationship("Node", foreign_keys=[peer_id])

    @property
    def fqdn(self) -> str:
        if self.network and self.network.dns_domain:
            return f"{self.name}.{self.network.dns_domain}"
        return self.name


class AuditEvent(Base):
    """Control-plane operation log entry."""

    __tablename__ = "audit_events"

    id = Column(Integer, primary_key=True)
    created_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    username = Column(String(64), nullable=True)
    action = Column(String(64), nullable=False, index=True)
    object_type = Column(String(32), nullable=False)
    object_id = Column(Integer, nullable=True)
    network_id = Column(Integer, nullable=True, index=True)
    details = Column(JSON, nullable=True)


class SystemSettings(Base):
    """Singleton control-plane settings editable from the UI."""

    __tablename__ = "system_settings"

    id = Column(Integer, primary_key=True)
    external_url = Column(String(255), nullable=True)
    default_setup_key_ttl_hours = Column(Integer, nullable=False, default=24)
    agent_poll_interval_seconds = Column(Integer, nullable=False, default=15)
    peer_cert_valid_days = Column(Integer, nullable=False, default=365)
    secret_key_encrypted = Column(Text, nullable=True)
    access_token_expire_minutes = Column(Integer, nullable=True)
    nebula_bin = Column(String(255), nullable=True)
    nebula_cert_bin = Column(String(255), nullable=True)
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class User(Base):
    """Control plane user account."""

    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    username = Column(String, unique=True, nullable=False)
    password_hash = Column(String, nullable=False)
    is_admin = Column(Boolean, default=False)
    role = Column(String(32), nullable=False, default="viewer")

    permissions = relationship(
        "UserNetworkPermission",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    totp = relationship(
        "UserTotp",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
    )
    recovery_codes = relationship(
        "UserRecoveryCode",
        back_populates="user",
        cascade="all, delete-orphan",
    )

    def __init__(self, **kwargs):
        if "role" not in kwargs:
            kwargs["role"] = (
                "system_admin" if kwargs.get("is_admin") else "viewer"
            )
        if "is_admin" not in kwargs:
            kwargs["is_admin"] = kwargs.get("role") == "system_admin"
        super().__init__(**kwargs)

    @property
    def network_ids(self) -> list[int]:
        return sorted(permission.network_id for permission in self.permissions)

    @property
    def totp_enabled(self) -> bool:
        return bool(self.totp and self.totp.confirmed_at is not None)


class UserTotp(Base):
    """Per-user TOTP secret; enabled once confirmed_at is set."""

    __tablename__ = "user_totp"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_user_totp_user_id"),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    secret_encrypted = Column(Text, nullable=False)
    confirmed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    user = relationship("User", back_populates="totp")


class UserRecoveryCode(Base):
    """One-time recovery code hash for a user's TOTP."""

    __tablename__ = "user_recovery_codes"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "code_hash", name="uq_user_recovery_codes_user_hash"
        ),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    code_hash = Column(String, nullable=False)
    used_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    user = relationship("User", back_populates="recovery_codes")


class UserNetworkPermission(Base):
    """Per-network access grant for a non-system user."""

    __tablename__ = "user_network_permissions"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "network_id", name="uq_user_network_permissions"
        ),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    network_id = Column(
        Integer,
        ForeignKey("networks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    user = relationship("User", back_populates="permissions")
    network = relationship("Network")


class ApiToken(Base):
    """Long-lived API token for MCP/automation, stored as a hash."""

    __tablename__ = "api_tokens"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_api_tokens_token_hash"),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name = Column(String(64), nullable=False)
    token_hash = Column(String, nullable=False)
    created_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    last_used_at = Column(DateTime(timezone=True), nullable=True)

    user = relationship("User")



class AgentRelease(Base):
    """Signed release manifest for the peer agent."""

    __tablename__ = "agent_releases"
    __table_args__ = (
        UniqueConstraint("version", name="uq_agent_releases_version"),
    )

    id = Column(Integer, primary_key=True)
    version = Column(String(64), nullable=False)
    manifest = Column(Text, nullable=False)
    signature = Column(Text, nullable=False)
    manifest_sha256 = Column(String(64), nullable=False)
    created_by_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    purged_at = Column(DateTime(timezone=True), nullable=True)

    created_by = relationship("User", foreign_keys=[created_by_id])


class AgentRollout(Base):
    """Staged rollout of a signed agent release to peers."""

    __tablename__ = "agent_rollouts"

    id = Column(Integer, primary_key=True)
    release_id = Column(
        Integer, ForeignKey("agent_releases.id"), nullable=False, index=True
    )
    previous_release_id = Column(
        Integer, ForeignKey("agent_releases.id"), nullable=True
    )
    network_id = Column(
        Integer, ForeignKey("networks.id", ondelete="SET NULL"), nullable=True, index=True
    )
    group_id = Column(
        Integer, ForeignKey("groups.id", ondelete="SET NULL"), nullable=True
    )
    canary_percent = Column(Integer, nullable=False, default=100)
    status = Column(String(16), nullable=False, default="active", index=True)
    pause_reason = Column(Text, nullable=True)
    created_by_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
    paused_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    release = relationship("AgentRelease", foreign_keys=[release_id])
    previous_release = relationship("AgentRelease", foreign_keys=[previous_release_id])
    network = relationship("Network")
    group = relationship("Group")
    created_by = relationship("User", foreign_keys=[created_by_id])
    targets = relationship(
        "AgentRolloutTarget",
        back_populates="rollout",
        cascade="all, delete-orphan",
    )


class AgentRolloutTarget(Base):
    """Peer selected into a rollout, with last reported rollout state."""

    __tablename__ = "agent_rollout_targets"
    __table_args__ = (
        UniqueConstraint(
            "rollout_id", "peer_id", name="uq_agent_rollout_targets_rollout_peer"
        ),
    )

    id = Column(Integer, primary_key=True)
    rollout_id = Column(
        Integer,
        ForeignKey("agent_rollouts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    peer_id = Column(
        Integer,
        ForeignKey("nodes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    state = Column(String(16), nullable=False, default="pending")
    last_error = Column(Text, nullable=True)
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    rollout = relationship("AgentRollout", back_populates="targets")
    peer = relationship("Node")

class Invitation(Base):
    """One-time account invitation; only the token hash is stored."""

    __tablename__ = "invitations"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_invitations_token_hash"),
    )

    id = Column(Integer, primary_key=True)
    token_hash = Column(String, nullable=False)
    role = Column(String(32), nullable=False, default="viewer")
    network_ids = Column(JSON, nullable=False, default=list)
    created_by_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    used_by_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used_at = Column(DateTime(timezone=True), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
