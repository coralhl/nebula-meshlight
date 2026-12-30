"""Desired state compiler for Nebula peers."""

import hashlib
import json

import yaml
from sqlalchemy.orm import Session

from app import models, schemas
from app.errors import ApiError


def _port_value(port):
    if isinstance(port, int):
        return port
    if port in ("any", "fragment") or "-" in port:
        return port
    return int(port)


def _rule(port, proto: str, matcher: dict, local_cidr: str | None = None) -> dict:
    rule = {"port": _port_value(port), "proto": proto}
    if "group" in matcher:
        rule["group"] = matcher["group"]
    else:
        rule["host"] = matcher.get("host", "any")
    if local_cidr is not None:
        rule["local_cidr"] = local_cidr
    return rule


def _sorted_rules(rules: list[dict]) -> list[dict]:
    unique = {
        json.dumps(rule, sort_keys=True, ensure_ascii=False): rule
        for rule in rules
    }
    return [
        unique[key]
        for key in sorted(unique)
    ]


def _peer_group_ids(peer: models.Node) -> set[int]:
    return {group.id for group in peer.groups}


def _route_applies_to_peer(route: models.Route, peer_group_ids: set[int]) -> bool:
    route_group_ids = {group.id for group in route.groups}
    if not route_group_ids:
        return True
    return bool(route_group_ids & peer_group_ids)


def _add_policy_rules(
    rules: list[dict], proto: str, ports: list[str], matcher: dict
) -> None:
    if proto == "icmp":
        rules.append(_rule("any", "icmp", matcher))
    elif proto == "any":
        rules.append(_rule("any", "any", matcher))
    else:
        for port in ports:
            rules.append(_rule(port, proto, matcher))


def _dns_zone(
    db: Session,
    network: models.Network,
    peers: list[models.Node],
    domain: str,
) -> list[schemas.DnsRecordState]:
    zone: dict[str, str] = {}
    for peer in peers:
        if peer.status == "revoked":
            continue
        if peer.dns_name and peer.ip:
            zone[f"{peer.dns_name}.{domain.lower()}"] = peer.ip

    peer_by_id = {peer.id: peer for peer in peers}
    records = (
        db.query(models.DnsRecord)
        .filter(models.DnsRecord.network_id == network.id)
        .order_by(models.DnsRecord.name)
        .all()
    )
    for record in records:
        if record.value:
            ip = record.value
        elif record.peer_id:
            peer = peer_by_id.get(record.peer_id) or db.get(
                models.Node, record.peer_id
            )
            if not peer or peer.status == "revoked" or not peer.ip:
                continue
            ip = peer.ip
        else:
            continue
        zone[f"{record.name}.{domain.lower()}"] = ip

    return [
        schemas.DnsRecordState(fqdn=fqdn, value=zone[fqdn])
        for fqdn in sorted(zone)
    ]


def compile_desired_state(
    db: Session, network: models.Network, peer: models.Node
) -> schemas.AgentStateResponse:
    """Compile the complete desired state for one peer."""
    all_peers = (
        db.query(models.Node)
        .filter(models.Node.network_id == network.id)
        .order_by(models.Node.id)
        .all()
    )
    active_peers = [p for p in all_peers if p.status == "active"]
    peer_map = {p.id: p for p in active_peers}
    if peer.status == "active":
        peer_map[peer.id] = peer

    lighthouses = [p for p in active_peers if p.is_lighthouse]
    for lighthouse in lighthouses:
        if not lighthouse.lighthouse_endpoint:
            raise ApiError(
                400,
                "lighthouse_endpoint_missing",
                f"Lighthouse {lighthouse.name} has no endpoint",
            )
    relays = [p for p in active_peers if p.is_relay]

    peer_group_ids = _peer_group_ids(peer)
    all_groups = (
        db.query(models.Group)
        .filter(models.Group.network_id == network.id)
        .order_by(models.Group.id)
        .all()
    )
    group_names = {group.id: group.name for group in all_groups}

    inbound_rules: list[dict] = []
    outbound_rules: list[dict] = []

    # --- Lighthouse reachability probes (ICMP diagnostics) ---
    if peer.is_lighthouse:
        for target_peer in active_peers:
            if target_peer.id == peer.id:
                continue
            # Symmetric ICMP diagnostics between the lighthouse and each peer.
            outbound_rules.append(
                _rule("any", "icmp", {"host": target_peer.name})
            )
            inbound_rules.append(
                _rule("any", "icmp", {"host": target_peer.name})
            )
    for lighthouse in lighthouses:
        if lighthouse.id == peer.id:
            continue
        inbound_rules.append(
            _rule("any", "icmp", {"host": lighthouse.name})
        )

    # --- Policies ---
    policies = (
        db.query(models.Policy)
        .filter(
            models.Policy.network_id == network.id,
            models.Policy.enabled.is_(True),
        )
        .order_by(models.Policy.id)
        .all()
    )
    for policy in policies:
        if policy.destination_type != "peer_group":
            continue
        if (
            policy.dest_group_id is None
            or policy.dest_group_id in peer_group_ids
        ):
            matcher = (
                {"group": group_names[policy.source_group_id]}
                if policy.source_group_id is not None
                else {"host": "any"}
            )
            _add_policy_rules(
                inbound_rules, policy.proto, policy.ports, matcher
            )
        if (
            policy.source_group_id is None
            or policy.source_group_id in peer_group_ids
        ):
            matcher = (
                {"group": group_names[policy.dest_group_id]}
                if policy.dest_group_id is not None
                else {"host": "any"}
            )
            _add_policy_rules(
                outbound_rules, policy.proto, policy.ports, matcher
            )

    # --- Routes ---
    routes = (
        db.query(models.Route)
        .filter(
            models.Route.network_id == network.id,
            models.Route.enabled.is_(True),
        )
        .order_by(models.Route.id)
        .all()
    )
    unsafe_routes: list[dict] = []
    gateway_routes: list[str] = []
    exit_route_pair: tuple[models.Route, models.Node] | None = None

    for route in routes:
        if route.via_peer_id == peer.id and peer.status == "active":
            cidr = "0.0.0.0/0" if route.kind == "exit" else route.cidr
            if cidr and cidr not in gateway_routes:
                gateway_routes.append(cidr)
            local_cidr = "0.0.0.0/0" if route.kind == "exit" else route.cidr
            if local_cidr:
                route_groups = sorted(route.groups, key=lambda g: g.id)
                if route_groups:
                    for group in route_groups:
                        inbound_rules.append(
                            _rule(
                                "any",
                                "any",
                                {"group": group.name},
                                local_cidr=local_cidr,
                            )
                        )
                else:
                    inbound_rules.append(
                        _rule(
                            "any",
                            "any",
                            {"host": "any"},
                            local_cidr=local_cidr,
                        )
                    )
            continue

        if not _route_applies_to_peer(route, peer_group_ids):
            continue
        gateway = peer_map.get(route.via_peer_id)
        if not gateway:
            continue

        outbound_rules.append(
            _rule("any", "any", {"host": gateway.name})
        )
        if route.kind == "exit":
            unsafe_routes.append(
                {"route": "0.0.0.0/1", "via": gateway.ip, "install": False}
            )
            unsafe_routes.append(
                {"route": "128.0.0.0/1", "via": gateway.ip, "install": False}
            )
            if exit_route_pair is None:
                exit_route_pair = (route, gateway)
        elif route.cidr:
            unsafe_routes.append({"route": route.cidr, "via": gateway.ip})

    unsafe_routes_sorted = sorted(
        {
            (item["route"], item["via"]): item for item in unsafe_routes
        }.items()
    )
    unsafe_routes = [item for _, item in unsafe_routes_sorted]

    # --- Resources (subnet/IP behind routing peers) ---
    resources = (
        db.query(models.Resource)
        .filter(
            models.Resource.network_id == network.id,
            models.Resource.enabled.is_(True),
        )
        .order_by(models.Resource.id)
        .all()
    )
    resource_group_members: dict[int, list[int]] = {}
    if resources:
        group_ids_rows = (
            db.query(
                models.ResourceGroupMember.resource_group_id,
                models.ResourceGroupMember.resource_id,
            )
            .join(
                models.ResourceGroup,
                models.ResourceGroup.id
                == models.ResourceGroupMember.resource_group_id,
            )
            .filter(models.ResourceGroup.network_id == network.id)
            .all()
        )
        for group_id, resource_id in group_ids_rows:
            resource_group_members.setdefault(group_id, []).append(resource_id)

    resource_policies: dict[int, list[models.Policy]] = {}
    for policy in policies:
        if policy.destination_type == "resource" and policy.resource_id:
            resource_policies.setdefault(policy.resource_id, []).append(policy)
        elif (
            policy.destination_type == "resource_group"
            and policy.resource_group_id
        ):
            for rid in resource_group_members.get(policy.resource_group_id, []):
                resource_policies.setdefault(rid, []).append(policy)

    for resource in resources:
        resource_cidr = (
            f"{resource.value}/32"
            if resource.kind == "ip"
            else resource.value
        )
        gateway = peer_map.get(resource.via_peer_id)
        if not gateway:
            continue
        if peer.id == gateway.id:
            if resource_cidr not in gateway_routes:
                gateway_routes.append(resource_cidr)
            for policy in resource_policies.get(resource.id, []):
                matcher = (
                    {"group": group_names[policy.source_group_id]}
                    if policy.source_group_id is not None
                    else {"host": "any"}
                )
                if policy.proto == "icmp":
                    inbound_rules.append(
                        _rule("any", "icmp", matcher, local_cidr=resource_cidr)
                    )
                elif policy.proto == "any":
                    inbound_rules.append(
                        _rule("any", "any", matcher, local_cidr=resource_cidr)
                    )
                else:
                    for port in policy.ports:
                        inbound_rules.append(
                            _rule(
                                port,
                                policy.proto,
                                matcher,
                                local_cidr=resource_cidr,
                            )
                        )
        else:
            matching = [
                policy
                for policy in resource_policies.get(resource.id, [])
                if policy.source_group_id is None
                or policy.source_group_id in peer_group_ids
            ]
            if not matching:
                continue
            unsafe_routes.append(
                {"route": resource_cidr, "via": gateway.ip}
            )
            gateway_matcher = {"host": gateway.name}
            for policy in matching:
                _add_policy_rules(
                    outbound_rules,
                    policy.proto,
                    policy.ports,
                    gateway_matcher,
                )

    unsafe_routes_sorted = sorted(
        {
            (item["route"], item["via"]): item for item in unsafe_routes
        }.items()
    )
    unsafe_routes = [item for _, item in unsafe_routes_sorted]

    # --- DNS ---
    domain = network.dns_domain
    dns_role = "disabled"
    dns_servers: list[str] = []
    dns_listen = None
    dns_records: list[schemas.DnsRecordState] = []

    if domain and lighthouses:
        dns_servers = sorted(lighthouse.ip for lighthouse in lighthouses)
        if peer.is_lighthouse:
            dns_role = "server"
            dns_listen = f"{peer.ip}:53"
            dns_records = _dns_zone(db, network, all_peers, domain)
            for proto in ("udp", "tcp"):
                inbound_rules.append(
                    _rule(53, proto, {"host": "any"})
                )
        else:
            dns_role = "client"
            for lighthouse in lighthouses:
                for proto in ("udp", "tcp"):
                    outbound_rules.append(
                        _rule(53, proto, {"host": lighthouse.name})
                    )

    dns_state = schemas.DnsState(
        role=dns_role,
        domain=domain,
        servers=dns_servers,
        listen=dns_listen,
        records=dns_records,
    )

    resolver_state = (
        schemas.ResolverState(domain=domain, servers=dns_servers)
        if dns_role == "client" and domain and dns_servers
        else None
    )

    # --- OS actions ---
    gateway_state = schemas.GatewayState(
        enabled=bool(gateway_routes),
        routes=sorted(gateway_routes),
        overlay_cidr=network.cidr,
    )

    if exit_route_pair:
        _, exit_gateway = exit_route_pair
        exclude_endpoints = {
            lighthouse.lighthouse_endpoint for lighthouse in lighthouses
        }
        if exit_gateway.lighthouse_endpoint:
            exclude_endpoints.add(exit_gateway.lighthouse_endpoint)
        exit_node_state = schemas.ExitNodeState(
            enabled=True,
            via=exit_gateway.ip,
            exclude=sorted(e for e in exclude_endpoints if e),
        )
    else:
        exit_node_state = schemas.ExitNodeState(
            enabled=False, via=None, exclude=[]
        )

    os_state = schemas.OsState(
        resolver=resolver_state,
        gateway=gateway_state,
        exit_node=exit_node_state,
    )

    # --- Lighthouse / relay topology ---
    if peer.is_lighthouse:
        lighthouse_hosts = [
            lh.ip for lh in lighthouses if lh.id != peer.id
        ]
    else:
        lighthouse_hosts = [lh.ip for lh in lighthouses]
    static_host_map: dict[str, list[str]] = {}
    for lighthouse in lighthouses:
        if peer.is_lighthouse and lighthouse.id == peer.id:
            continue
        static_host_map[lighthouse.ip] = [lighthouse.lighthouse_endpoint]

    relay_ips = [relay.ip for relay in relays]
    relay_cfg = None
    if peer.is_relay:
        relay_cfg = {"am_relay": True}
    elif relay_ips:
        relay_cfg = {
            "relays": relay_ips,
            "am_relay": False,
            "use_relays": True,
        }

    blocked = {
        fingerprint
        for (fingerprint,) in db.query(models.Node.cert_fingerprint)
        .filter(
            models.Node.network_id == network.id,
            models.Node.status == "revoked",
            models.Node.cert_fingerprint.isnot(None),
        )
        .all()
    }
    blocked.update(
        fingerprint
        for (fingerprint,) in db.query(models.PeerCertBlocklist.fingerprint)
        .filter(models.PeerCertBlocklist.network_id == network.id)
        .all()
    )
    revoked_fingerprints = sorted(blocked)

    firewall = {
        "inbound": _sorted_rules(inbound_rules),
        "outbound": _sorted_rules(outbound_rules),
    }

    pki: dict = {
        "ca": "/etc/nebula/ca.crt",
        "cert": "/etc/nebula/node.crt",
        "key": "/etc/nebula/node.key",
    }
    if revoked_fingerprints:
        pki["blocklist"] = revoked_fingerprints

    tun: dict = {
        "dev": "nebula0",
        "mtu": 1300,
        "drop_local_broadcast": True,
        "drop_multicast": True,
    }
    if unsafe_routes:
        tun["unsafe_routes"] = unsafe_routes

    nebula_cfg: dict = {
        "pki": pki,
        "static_host_map": static_host_map,
        "lighthouse": {
            "am_lighthouse": bool(peer.is_lighthouse),
            "hosts": lighthouse_hosts,
        },
    }
    if relay_cfg:
        nebula_cfg["relay"] = relay_cfg
    nebula_cfg["listen"] = {"host": "0.0.0.0", "port": 4242}
    nebula_cfg["tun"] = tun
    nebula_cfg["firewall"] = firewall
    nebula_cfg["stats"] = {
        "type": "prometheus",
        "listen": "127.0.0.1:8080",
        "path": "/metrics",
        "interval": "30s",
    }

    nebula_yaml = yaml.safe_dump(nebula_cfg, sort_keys=False)

    ca = db.get(models.CA, network.ca_id)
    ca_crt = ca.crt if ca else ""

    probe_targets = (
        [
            {"peer_id": target_peer.id, "ip": target_peer.ip}
            for target_peer in active_peers
            if target_peer.id != peer.id
        ]
        if peer.is_lighthouse
        else []
    )

    payload = {
        "peer": {
            "id": peer.id,
            "network_id": peer.network_id,
            "name": peer.name,
            "ip": peer.ip,
        },
        "nebula_config": nebula_yaml,
        "cert": peer.cert or "",
        "ca_crt": ca_crt,
        "probe_targets": probe_targets,
        "dns": dns_state.model_dump(),
        "os": os_state.model_dump(),
    }
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return schemas.AgentStateResponse(
        state_version=network.state_version,
        state_hash=f"sha256:{digest}",
        **payload,
    )
