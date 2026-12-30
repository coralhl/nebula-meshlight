"""Tests for the v1 SQLAlchemy models and migration chain."""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session

from app import models
from app.database import Base

ROOT = Path(__file__).resolve().parent.parent


def test_metadata_contains_v1_tables():
    expected = {
        "ca",
        "networks",
        "nodes",
        "groups",
        "node_groups",
        "setup_keys",
        "policies",
        "routes",
        "route_groups",
        "dns_records",
        "resource_group_members",
        "system_settings",
        "audit_events",
        "users",
        "user_network_permissions",
        "invitations",
        "user_totp",
        "user_recovery_codes",
        "peer_cert_blocklist",
        "api_tokens",
    }
    assert expected <= set(Base.metadata.tables)
    assert "node_metrics" not in Base.metadata.tables


def test_nodes_columns_and_relationships():
    columns = models.Node.__table__.c
    for name in (
        "network_id",
        "public_key",
        "dns_name",
        "is_lighthouse",
        "is_relay",
        "lighthouse_endpoint",
        "cert_fingerprint",
        "agent_token_hash",
        "status",
        "last_seen",
        "applied_state_hash",
        "applied_state_version",
        "agent_version",
        "hostname",
        "os",
        "arch",
        "os_version",
        "kernel_version",
        "agent_status",
        "last_error",
        "created_at",
        "updated_at",
    ):
        assert name in columns, name
    assert "key" not in columns
    assert "legacy_key" not in columns
    assert "groups" not in columns
    assert "legacy_groups" not in columns
    assert "groups" in models.Node.__mapper__.relationships

    constraints = {
        constraint.name
        for constraint in models.Node.__table__.constraints
        if constraint.name
    }
    assert {
        "uq_nodes_network_name",
        "uq_nodes_network_ip",
        "uq_nodes_network_dns_name",
        "uq_nodes_agent_token_hash",
    } <= constraints


def test_metadata_creates_on_sqlite_and_relationships_work():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    assert "networks" in inspect(engine).get_table_names()

    with Session(engine) as session:
        ca = models.CA(name="corp-ca", crt="ca-crt", key_encrypted="ca-key")
        network = models.Network(
            name="office",
            cidr="10.50.0.0/16",
            dns_domain="office.nebula",
            ca=ca,
        )
        group = models.Group(name="servers", network=network)
        peer = models.Node(
            name="laptop-1",
            ip="10.50.0.42",
            dns_name="laptop-1",
            public_key="pub",
            network=network,
            groups=[group],
            status="active",
            is_lighthouse=False,
            is_relay=False,
        )
        setup_key = models.SetupKey(
            network=network,
            name="laptops",
            key_hash="hash",
            reusable=False,
            expires_at=models.utcnow(),
        )
        policy = models.Policy(
            network=network,
            name="web-to-db",
            proto="tcp",
            ports=["5432"],
            dest_group=group,
        )
        route = models.Route(
            network=network,
            name="lan",
            kind="subnet",
            cidr="192.168.10.0/24",
            via_peer=peer,
            groups=[group],
        )
        record = models.DnsRecord(
            network=network,
            name="db",
            peer=peer,
        )
        session.add_all(
            [ca, network, group, peer, setup_key, policy, route, record]
        )
        session.commit()

        loaded_peer = session.query(models.Node).one()
        assert loaded_peer.groups[0].name == "servers"
        assert loaded_peer.network.name == "office"
        assert session.query(models.Policy).one().ports == ["5432"]
        assert session.query(models.Route).one().groups[0].name == "servers"
        assert session.query(models.DnsRecord).one().peer.name == "laptop-1"


def test_migration_chain_head():
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    assert ScriptDirectory.from_config(config).get_heads() == ["0010_agent_rollouts"]
