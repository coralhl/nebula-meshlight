"""Contract tests for pydantic schemas defined in API.md."""

from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.schemas import (
    AgentStateResponse,
    CACreate,
    CAOut,
    DnsRecordCreate,
    DnsRecordUpdate,
    EnrollRequest,
    GroupUpdate,
    HeartbeatRequest,
    NetworkCreate,
    NetworkUpdate,
    Page,
    PeerOut,
    PeerUpdate,
    PolicyCreate,
    PolicyUpdate,
    RouteCreate,
    RouteUpdate,
    SetupKeyCreate,
    SetupKeyOut,
    SetupKeySecretOut,
)

VALID_HASH = "sha256:" + "a" * 64
VALID_KEY = "nbsk_" + "a" * 32


def _agent_state(**overrides):
    data = {
        "state_version": 8,
        "state_hash": VALID_HASH,
        "peer": {
            "id": 42,
            "network_id": 1,
            "name": "laptop-1",
            "ip": "10.50.0.42",
        },
        "nebula_config": "pki:\n  ca: /etc/nebula/ca.crt\n",
        "cert": "-----BEGIN NEBULA CERTIFICATE-----\n",
        "ca_crt": "-----BEGIN NEBULA CERTIFICATE-----\n",
        "dns": {
            "role": "client",
            "domain": "office.nebula",
            "servers": ["10.50.0.1"],
            "listen": None,
            "records": [],
        },
        "os": {
            "resolver": {
                "mechanism": "systemd-resolved",
                "domain": "office.nebula",
                "servers": ["10.50.0.1"],
            },
            "gateway": {"enabled": False, "routes": []},
            "exit_node": {"enabled": False, "via": None, "exclude": []},
        },
    }
    data.update(overrides)
    return data


def _enroll_payload(**overrides):
    data = {
        "setup_key": VALID_KEY,
        "name": "laptop-1",
        "hostname": "laptop-1.local",
        "public_key": "public-key",
        "os": "linux",
        "agent_version": "0.1.0",
    }
    data.update(overrides)
    return data


def test_network_create_validation():
    network = NetworkCreate(
        name="office",
        cidr="10.50.0.0/16",
        ca_id=1,
        dns_domain="office.nebula",
    )
    assert network.cidr == "10.50.0.0/16"

    with pytest.raises(ValidationError):
        NetworkCreate(name="office", cidr="10.50.0.1/16", ca_id=1)
    with pytest.raises(ValidationError):
        NetworkCreate(name="office", cidr="10.50.0.0/30", ca_id=1)
    with pytest.raises(ValidationError):
        NetworkCreate(name="office", cidr="fd00::/64", ca_id=1)
    with pytest.raises(ValidationError):
        NetworkCreate(name="office", cidr="10.50.0.0/16", ca_id=1, extra=1)


def test_network_dns_domain_is_lowercase_and_nullable_in_patch():
    with pytest.raises(ValidationError):
        NetworkCreate(name="office", cidr="10.50.0.0/16", ca_id=1, dns_domain="Office.Nebula")

    patch = NetworkUpdate(dns_domain=None)
    assert patch.model_dump(exclude_unset=True) == {"dns_domain": None}
    with pytest.raises(ValidationError):
        NetworkUpdate(name=None)


def test_peer_update_nullability_and_formats():
    patch = PeerUpdate(lighthouse_endpoint=None, group_ids=[5, 2, 2])
    assert patch.lighthouse_endpoint is None
    assert patch.group_ids == [2, 5]

    with pytest.raises(ValidationError):
        PeerUpdate(name=None)
    with pytest.raises(ValidationError):
        PeerUpdate(dns_name="Bad_Name")
    with pytest.raises(ValidationError):
        PeerUpdate(lighthouse_endpoint="vpn.example.com")
    assert PeerUpdate(lighthouse_endpoint="vpn.example.com:4242").lighthouse_endpoint


def test_group_name_and_patch():
    with pytest.raises(ValidationError):
        GroupUpdate(name="any")
    with pytest.raises(ValidationError):
        GroupUpdate(name=None)
    assert GroupUpdate(description=None).description is None


def test_setup_key_validation():
    key = SetupKeyCreate(name="laptops")
    assert key.reusable is False
    assert key.expires_at is None

    with pytest.raises(ValidationError):
        SetupKeyCreate(name="once", max_uses=2)
    assert SetupKeyCreate(name="many", reusable=True, max_uses=2).max_uses == 2

    future = datetime.now(timezone.utc) + timedelta(hours=1)
    assert SetupKeyCreate(name="future", expires_at=future).expires_at == future

    past = datetime.now(timezone.utc) - timedelta(hours=1)
    with pytest.raises(ValidationError):
        SetupKeyCreate(name="past", expires_at=past)

    too_far = datetime.now(timezone.utc) + timedelta(days=366)
    with pytest.raises(ValidationError):
        SetupKeyCreate(name="far", expires_at=too_far)

    naive = datetime.now() + timedelta(hours=1)
    with pytest.raises(ValidationError):
        SetupKeyCreate(name="naive", expires_at=naive)


def test_policy_ports_normalization():
    policy = PolicyCreate(
        name="web",
        proto="tcp",
        ports=["443", "80", "80", "8000-8100", "8050-8200"],
    )
    assert policy.ports == ["80", "443", "8000-8200"]

    any_policy = PolicyCreate(name="all", proto="any", ports=["any"])
    assert any_policy.ports == ["any"]

    icmp_policy = PolicyCreate(name="ping", proto="icmp", ports=["any"])
    assert icmp_policy.ports == []

    with pytest.raises(ValidationError):
        PolicyCreate(name="bad", proto="tcp", ports=["any"])
    with pytest.raises(ValidationError):
        PolicyCreate(name="bad", proto="tcp", ports=["9000-8000"])
    with pytest.raises(ValidationError):
        PolicyCreate(name="bad", proto="tcp", ports=[])
    with pytest.raises(ValidationError):
        PolicyCreate(name="bad", proto="any", ports=["80"])
    with pytest.raises(ValidationError):
        PolicyCreate(name="bad", proto="icmp", ports=["80"])

    update = PolicyUpdate(proto="tcp", ports=["443", "80"])
    assert update.ports == ["80", "443"]
    with pytest.raises(ValidationError):
        PolicyUpdate(ports=["bad"])


def test_route_validation():
    route = RouteCreate(
        name="lan",
        kind="subnet",
        cidr="192.168.10.0/24",
        via_peer_id=7,
        group_ids=[2],
    )
    assert route.cidr == "192.168.10.0/24"

    exit_route = RouteCreate(
        name="internet",
        kind="exit",
        via_peer_id=8,
        group_ids=[2],
    )
    assert exit_route.cidr is None

    with pytest.raises(ValidationError):
        RouteCreate(name="bad", kind="subnet", via_peer_id=7)
    with pytest.raises(ValidationError):
        RouteCreate(name="bad", kind="subnet", cidr="0.0.0.0/0", via_peer_id=7)
    with pytest.raises(ValidationError):
        RouteCreate(name="bad", kind="exit", cidr="192.168.10.0/24", via_peer_id=7, group_ids=[2])
    with pytest.raises(ValidationError):
        RouteCreate(name="bad", kind="exit", via_peer_id=7)

    assert RouteUpdate(cidr=None).cidr is None


def test_dns_record_exactly_one_target():
    peer_record = DnsRecordCreate(name="db", peer_id=7)
    assert peer_record.peer_id == 7
    value_record = DnsRecordCreate(name="printer", value="192.168.10.25")
    assert value_record.value == "192.168.10.25"

    with pytest.raises(ValidationError):
        DnsRecordCreate(name="db", peer_id=7, value="192.168.10.25")
    with pytest.raises(ValidationError):
        DnsRecordCreate(name="db")
    with pytest.raises(ValidationError):
        DnsRecordCreate(name="Bad", peer_id=7)
    with pytest.raises(ValidationError):
        DnsRecordCreate(name="db", value="not-an-ip")

    with pytest.raises(ValidationError):
        DnsRecordUpdate(peer_id=7, value="192.168.10.25")
    assert DnsRecordUpdate(peer_id=None, value="192.168.10.25").peer_id is None


def test_agent_enroll_validation():
    enroll = EnrollRequest(**_enroll_payload())
    assert enroll.os == "linux"

    windows = EnrollRequest(**_enroll_payload(os="windows"))
    assert windows.os == "windows"
    platform = EnrollRequest(
        **_enroll_payload(
            arch="amd64",
            os_version="Arch Linux",
            kernel_version="7.3.9-arch1-1",
        )
    )
    assert platform.arch == "amd64"
    assert platform.os_version == "Arch Linux"

    with pytest.raises(ValidationError):
        EnrollRequest(**_enroll_payload(arch="bad arch"))

    with pytest.raises(ValidationError):
        EnrollRequest(**_enroll_payload(setup_key="bad"))
    with pytest.raises(ValidationError):
        EnrollRequest(**_enroll_payload(os="darwin"))
    with pytest.raises(ValidationError):
        EnrollRequest(**_enroll_payload(extra=1))


def test_agent_state_validation():
    state = AgentStateResponse(**_agent_state())
    assert state.state_hash == VALID_HASH

    with pytest.raises(ValidationError):
        AgentStateResponse(**_agent_state(state_hash="sha256:short"))
    with pytest.raises(ValidationError):
        bad = _agent_state()
        bad["peer"]["ip"] = "bad"
        AgentStateResponse(**bad)
    with pytest.raises(ValidationError):
        bad = _agent_state()
        bad["dns"]["records"] = [{"fqdn": "db", "value": "10.50.0.7"}]
        AgentStateResponse(**bad)


def test_heartbeat_validation():
    payload = {
        "applied_state_version": 7,
        "applied_state_hash": VALID_HASH,
        "agent_version": "0.1.0",
        "hostname": "laptop-1.local",
        "status": "ok",
        "telemetry": {"peers_connected": 3, "uptime_seconds": 3600},
    }
    hb = HeartbeatRequest(**payload)
    assert hb.telemetry["peers_connected"] == 3

    with pytest.raises(ValidationError):
        HeartbeatRequest(**{**payload, "status": "unknown"})
    with pytest.raises(ValidationError):
        HeartbeatRequest(**{**payload, "applied_state_hash": "sha256:abc"})
    with pytest.raises(ValidationError):
        HeartbeatRequest(**{**payload, "telemetry": {f"k{i}": 1 for i in range(33)}})
    with pytest.raises(ValidationError):
        HeartbeatRequest(**{**payload, "telemetry": {"x": float("nan")}})


def test_response_models_never_expose_private_keys():
    assert "key" not in CAOut.model_fields
    assert "key" not in PeerOut.model_fields
    assert "cert" not in PeerOut.model_fields
    assert "key" not in SetupKeyOut.model_fields
    assert "key" in SetupKeySecretOut.model_fields


def test_page_generic():
    page = Page[int](items=[1, 2], total=2, limit=50, offset=0)
    assert page.total == 2
    with pytest.raises(ValidationError):
        Page[int](items=[], total=0, limit=201, offset=0)


def test_legacy_endpoints_removed_from_app():
    from app.main import app

    paths = {route.path for route in app.routes}
    assert "/api/ca" not in paths
    assert "/api/nodes" not in paths
    assert "/api/auth/login" in paths
