"""MCP tools and resources for managing Nebula Meshlight."""

import json
from typing import Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ResourceError, ToolError

from . import __version__
from .client import NMLClient, NMLError

DOCS_REFERENCE = """# Nebula Meshlight MCP reference

- Networks contain peers, groups, policies, resources, exit nodes and DNS records.
- Peers are created by agents via setup keys. A revoked peer can be permanently deleted only in the UI (`Peers -> Delete permanently`); MCP does not expose destructive or step-up operations.
- Resources (`/resources`) expose a CIDR or IP behind a routing peer. A policy targeting a resource or resource group is required; creating/changing a resource reissues the routing peer certificate.
- Exit nodes (`/routes`, kind=exit) route internet traffic through a gateway peer for distribution groups. No policy is required for exit routes; distribution groups are required.
- Site-to-site: add both gateway peers to a group, create a LAN resource per gateway, add two directional policies (`gateways -> lan-a`, `gateways -> lan-b`), and configure static routes on LAN routers.
- Audit events for MCP calls include `source: mcp`.
- Destructive/step-up operations (delete network/CA, revoke/rotate peer, secret settings, backup import, users/invitations) are intentionally not exposed via MCP; perform them in the NML UI with step-up confirmation.
- API token plaintext is never returned by MCP tools; create/inspect tokens in UI -> Security -> API tokens.
"""


def _api(call, *args, **kwargs):
    try:
        return call(*args, **kwargs)
    except NMLError as exc:
        raise ToolError(str(exc)) from exc


def _clean(mapping: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in mapping.items() if value is not None}


def create_server(
    client: NMLClient, *, enable_writes: bool = False
) -> MCPServer:
    server = MCPServer(
        name="nebula-meshlight",
        title="Nebula Meshlight",
        description="Manage Nebula Meshlight control plane networks and peers.",
        version=__version__,
        instructions=(
            "Nebula Meshlight control plane. Start with list_networks and "
            "get_network_status. Read-only tools are always available. Write "
            "tools are registered only when NML_MCP_ENABLE_WRITES=1 and require "
            "dry_run preview followed by confirm=true. Sensitive step-up "
            "operations are not exposed; use the NML UI."
        ),
    )

    # ---- read-only tools -------------------------------------------------
    @server.tool(description="Return the authenticated NML user, role and accessible networks.")
    def get_current_user() -> Any:
        return _api(client.get, "/api/v1/auth/me")

    @server.tool(description="List NML networks visible to the token.")
    def list_networks(limit: int = 200, offset: int = 0) -> Any:
        return _api(client.get, "/api/v1/networks", params={"limit": limit, "offset": offset})

    @server.tool(description="Get status, presence and OS counts for a network.")
    def get_network_status(network_id: int) -> Any:
        return _api(client.get, f"/api/v1/networks/{network_id}/status")

    @server.tool(description="List peers in a network with presence, drift, platform and certificate metadata.")
    def list_peers(
        network_id: int,
        status: str | None = None,
        group_id: int | None = None,
        role: str | None = None,
        q: str | None = None,
        include_revoked: bool = False,
        limit: int = 200,
        offset: int = 0,
    ) -> Any:
        return _api(
            client.get,
            f"/api/v1/networks/{network_id}/peers",
            params={
                "status": status,
                "group_id": group_id,
                "role": role,
                "q": q,
                "include_revoked": include_revoked,
                "limit": limit,
                "offset": offset,
            },
        )

    @server.tool(description="Get one peer by ID.")
    def get_peer(network_id: int, peer_id: int) -> Any:
        return _api(client.get, f"/api/v1/networks/{network_id}/peers/{peer_id}")

    @server.tool(description="Get desired state for a peer (no private key is included).")
    def get_peer_config(network_id: int, peer_id: int) -> Any:
        state = _api(client.get, f"/api/v1/networks/{network_id}/peers/{peer_id}/config")
        if isinstance(state, dict):
            state = {k: v for k, v in state.items() if k not in ("cert", "ca_crt")}
        return state

    @server.tool(description="Get recent agent log lines for a peer.")
    def get_peer_logs(network_id: int, peer_id: int) -> Any:
        return _api(client.get, f"/api/v1/networks/{network_id}/peers/{peer_id}/logs")

    @server.tool(description="List peer groups in a network.")
    def list_groups(network_id: int) -> Any:
        return _api(client.get, f"/api/v1/networks/{network_id}/groups", params={"limit": 200})

    @server.tool(description="List firewall/access policies in a network.")
    def list_policies(network_id: int) -> Any:
        return _api(client.get, f"/api/v1/networks/{network_id}/policies", params={"limit": 200})

    @server.tool(description="List resources (subnets/IPs behind routing peers).")
    def list_resources(network_id: int) -> Any:
        return _api(client.get, f"/api/v1/networks/{network_id}/resources", params={"limit": 200})

    @server.tool(description="List resource groups in a network.")
    def list_resource_groups(network_id: int) -> Any:
        return _api(client.get, f"/api/v1/networks/{network_id}/resource-groups", params={"limit": 200})

    @server.tool(description="List routes and exit nodes in a network.")
    def list_routes(network_id: int) -> Any:
        return _api(client.get, f"/api/v1/networks/{network_id}/routes", params={"limit": 200})

    @server.tool(description="List DNS records in a network.")
    def list_dns_records(network_id: int) -> Any:
        return _api(client.get, f"/api/v1/networks/{network_id}/dns-records", params={"limit": 200})

    @server.tool(description="List setup key metadata (secrets are never returned).")
    def list_setup_keys(network_id: int) -> Any:
        return _api(client.get, f"/api/v1/networks/{network_id}/setup-keys", params={"limit": 200})

    @server.tool(description="Get binary and agent version update information.")
    def get_updates(network_id: int | None = None) -> Any:
        return _api(client.get, "/api/v1/updates", params={"network_id": network_id})

    @server.tool(description="List audit events.")
    def list_audit_events(
        network_id: int | None = None,
        action: str | None = None,
        object_type: str | None = None,
        username: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Any:
        return _api(
            client.get,
            "/api/v1/audit-events",
            params={
                "network_id": network_id,
                "action": action,
                "object_type": object_type,
                "username": username,
                "limit": limit,
                "offset": offset,
            },
        )

    @server.tool(description="Get backup status and whether import is allowed.")
    def get_backup_status() -> Any:
        return _api(client.get, "/api/v1/backup/status")

    @server.tool(description="List users (does not expose passwords or TOTP secrets).")
    def list_users() -> Any:
        return _api(client.get, "/api/v1/users")

    @server.tool(description="List invitations (does not expose tokens).")
    def list_invitations() -> Any:
        return _api(client.get, "/api/v1/invitations")

    # ---- MCP resources ---------------------------------------------------
    @server.resource(
        "nml://docs/reference",
        description="Nebula Meshlight operations reference and MCP safety notes.",
        mime_type="text/markdown",
    )
    def docs_reference() -> str:
        return DOCS_REFERENCE

    @server.resource(
        "nml://network/{network_id}/overview",
        description="Network overview: status counts, peers and platform summary.",
        mime_type="text/markdown",
    )
    def network_overview(network_id: str) -> str:
        try:
            network = _api(client.get, f"/api/v1/networks/{int(network_id)}")
            status = _api(client.get, f"/api/v1/networks/{int(network_id)}/status")
            peers = _api(
                client.get,
                f"/api/v1/networks/{int(network_id)}/peers",
                params={"limit": 200, "include_revoked": True},
            )
        except ToolError as exc:
            raise ResourceError(str(exc)) from exc
        lines = [
            f"# Network {network.get('name')} ({network.get('cidr')})",
            f"State version: {network.get('state_version')}; DNS: {network.get('dns_domain') or '—'}",
            f"Peers: {status.get('peers')}",
            "",
            "| Peer | IP | Status | Presence | Agent | OS | Drift |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
        for peer in peers.get("items", []):
            os_text = peer.get("os") or "—"
            if peer.get("arch"):
                os_text += f"/{peer['arch']}"
            lines.append(
                "| {name} | {ip} | {status} | {presence} | {agent} | {os} | {drift} |".format(
                    name=peer.get("name"),
                    ip=peer.get("ip"),
                    status=peer.get("status"),
                    presence=peer.get("presence"),
                    agent=peer.get("agent_status") or "—",
                    os=os_text,
                    drift="yes" if peer.get("drift_detected") else "no",
                )
            )
        return "\n".join(lines)

    @server.resource(
        "nml://network/{network_id}/peer/{peer_id}",
        description="Peer card without secrets.",
        mime_type="text/markdown",
    )
    def peer_card(network_id: str, peer_id: str) -> str:
        try:
            peer = _api(
                client.get,
                f"/api/v1/networks/{int(network_id)}/peers/{int(peer_id)}",
            )
        except ToolError as exc:
            raise ResourceError(str(exc)) from exc
        fields = (
            ("Name", peer.get("name")),
            ("IP", peer.get("ip")),
            ("DNS", peer.get("dns_name")),
            ("Status", peer.get("status")),
            ("Presence", peer.get("presence")),
            ("Agent", peer.get("agent_status")),
            ("Agent version", peer.get("agent_version")),
            ("Hostname", peer.get("hostname")),
            ("OS", peer.get("os")),
            ("Architecture", peer.get("arch")),
            ("OS version", peer.get("os_version")),
            ("Kernel", peer.get("kernel_version")),
            ("Groups", peer.get("group_ids")),
            ("Drift", peer.get("drift_files") if peer.get("drift_detected") else "no"),
            ("Last error", peer.get("last_error")),
            ("Last seen", peer.get("last_seen")),
            ("Certificate fingerprint", peer.get("cert_fingerprint")),
        )
        return "\n".join(f"- **{label}**: {value if value not in (None, '') else '—'}" for label, value in fields)

    @server.resource(
        "nml://network/{network_id}/peer/{peer_id}/desired-state",
        description="Desired Nebula config and OS actions without private keys.",
        mime_type="application/json",
    )
    def peer_desired_state(network_id: str, peer_id: str) -> str:
        try:
            state = _api(
                client.get,
                f"/api/v1/networks/{int(network_id)}/peers/{int(peer_id)}/config",
            )
        except ToolError as exc:
            raise ResourceError(str(exc)) from exc
        if isinstance(state, dict):
            state = {
                key: value
                for key, value in state.items()
                if key not in ("cert", "ca_crt")
            }
        return json.dumps(state, ensure_ascii=False, indent=2)

    # ---- write tools -----------------------------------------------------
    if not enable_writes:
        return server

    def write_preview_or_call(
        method: str,
        path: str,
        body: dict[str, Any] | None,
        dry_run: bool,
        confirm: bool,
        steps: list[dict[str, Any]] | None = None,
    ) -> Any:
        if dry_run:
            return {
                "dry_run": True,
                "method": method,
                "path": path,
                "body": body,
                "next_steps": steps or [],
            }
        if not confirm:
            raise ToolError(
                "This tool changes NML state. Review it with dry_run=true, "
                "then repeat with confirm=true."
            )
        result = _api(client.request, method, path, json_body=body)
        if steps and result is not None:
            executed = []
            for step in steps:
                executed.append(
                    _api(
                        client.request,
                        step["method"],
                        step["path"],
                        json_body=step.get("body"),
                    )
                )
            if isinstance(result, dict):
                result = {**result, "follow_up_results": executed}
        return result

    def reissue_step(network_id: int, peer_id: int) -> dict[str, Any]:
        return {
            "method": "POST",
            "path": f"/api/v1/networks/{network_id}/peers/{peer_id}/reissue-cert",
        }

    @server.tool(description="Create a peer group. Requires dry_run preview and confirm=true.")
    def create_group(
        network_id: int,
        name: str,
        description: str | None = None,
        dry_run: bool = False,
        confirm: bool = False,
    ) -> Any:
        body = _clean({"name": name, "description": description})
        return write_preview_or_call(
            "POST",
            f"/api/v1/networks/{network_id}/groups",
            body,
            dry_run,
            confirm,
        )

    @server.tool(description="Update a peer group. Requires dry_run preview and confirm=true.")
    def update_group(
        network_id: int,
        group_id: int,
        name: str | None = None,
        description: str | None = None,
        dry_run: bool = False,
        confirm: bool = False,
    ) -> Any:
        body = _clean({"name": name, "description": description})
        return write_preview_or_call(
            "PATCH",
            f"/api/v1/networks/{network_id}/groups/{group_id}",
            body,
            dry_run,
            confirm,
        )

    @server.tool(description="Create a resource group. Requires dry_run preview and confirm=true.")
    def create_resource_group(
        network_id: int,
        name: str,
        description: str | None = None,
        dry_run: bool = False,
        confirm: bool = False,
    ) -> Any:
        body = _clean({"name": name, "description": description})
        return write_preview_or_call(
            "POST",
            f"/api/v1/networks/{network_id}/resource-groups",
            body,
            dry_run,
            confirm,
        )

    @server.tool(
        description=(
            "Create an access policy. destination_type is peer_group, resource or "
            "resource_group. Requires dry_run preview and confirm=true."
        )
    )
    def create_policy(
        network_id: int,
        name: str,
        proto: str,
        ports: list[str],
        destination_type: str = "peer_group",
        source_group_id: int | None = None,
        dest_group_id: int | None = None,
        resource_id: int | None = None,
        resource_group_id: int | None = None,
        description: str | None = None,
        enabled: bool = True,
        dry_run: bool = False,
        confirm: bool = False,
    ) -> Any:
        body = _clean(
            {
                "name": name,
                "description": description,
                "enabled": enabled,
                "source_group_id": source_group_id,
                "destination_type": destination_type,
                "dest_group_id": dest_group_id,
                "resource_id": resource_id,
                "resource_group_id": resource_group_id,
                "proto": proto,
                "ports": ports,
            }
        )
        return write_preview_or_call(
            "POST",
            f"/api/v1/networks/{network_id}/policies",
            body,
            dry_run,
            confirm,
        )

    @server.tool(description="Update an access policy. Requires dry_run preview and confirm=true.")
    def update_policy(
        network_id: int,
        policy_id: int,
        name: str | None = None,
        description: str | None = None,
        enabled: bool | None = None,
        proto: str | None = None,
        ports: list[str] | None = None,
        dry_run: bool = False,
        confirm: bool = False,
    ) -> Any:
        body = _clean(
            {
                "name": name,
                "description": description,
                "enabled": enabled,
                "proto": proto,
                "ports": ports,
            }
        )
        return write_preview_or_call(
            "PATCH",
            f"/api/v1/networks/{network_id}/policies/{policy_id}",
            body,
            dry_run,
            confirm,
        )

    @server.tool(
        description=(
            "Create a resource (kind=cidr or ip) behind a routing peer. Reissues "
            "the routing peer certificate. Requires dry_run preview and confirm=true."
        )
    )
    def create_resource(
        network_id: int,
        name: str,
        kind: str,
        value: str,
        via_peer_id: int,
        resource_group_ids: list[int] | None = None,
        description: str | None = None,
        enabled: bool = True,
        dry_run: bool = False,
        confirm: bool = False,
    ) -> Any:
        body = _clean(
            {
                "name": name,
                "description": description,
                "kind": kind,
                "value": value,
                "via_peer_id": via_peer_id,
                "resource_group_ids": resource_group_ids or [],
                "enabled": enabled,
            }
        )
        return write_preview_or_call(
            "POST",
            f"/api/v1/networks/{network_id}/resources",
            body,
            dry_run,
            confirm,
            steps=[reissue_step(network_id, via_peer_id)],
        )

    @server.tool(
        description=(
            "Update a resource. Reissues the routing peer certificate. "
            "Requires dry_run preview and confirm=true."
        )
    )
    def update_resource(
        network_id: int,
        resource_id: int,
        name: str | None = None,
        description: str | None = None,
        value: str | None = None,
        via_peer_id: int | None = None,
        resource_group_ids: list[int] | None = None,
        enabled: bool | None = None,
        dry_run: bool = False,
        confirm: bool = False,
    ) -> Any:
        body = _clean(
            {
                "name": name,
                "description": description,
                "value": value,
                "via_peer_id": via_peer_id,
                "resource_group_ids": resource_group_ids,
                "enabled": enabled,
            }
        )
        if dry_run:
            steps = [reissue_step(network_id, via_peer_id)] if via_peer_id else []
            return write_preview_or_call(
                "PATCH",
                f"/api/v1/networks/{network_id}/resources/{resource_id}",
                body,
                True,
                confirm,
                steps=steps,
            )
        if not confirm:
            raise ToolError(
                "This tool changes NML state. Review it with dry_run=true, "
                "then repeat with confirm=true."
            )
        result = _api(
            client.request,
            "PATCH",
            f"/api/v1/networks/{network_id}/resources/{resource_id}",
            json_body=body,
        )
        peer_id = via_peer_id or (result.get("via_peer_id") if isinstance(result, dict) else None)
        if peer_id:
            _api(
                client.request,
                "POST",
                f"/api/v1/networks/{network_id}/peers/{peer_id}/reissue-cert",
            )
        return result

    @server.tool(
        description=(
            "Create an exit node route for distribution groups. Reissues the "
            "gateway peer certificate. Requires dry_run preview and confirm=true."
        )
    )
    def create_exit_node(
        network_id: int,
        name: str,
        via_peer_id: int,
        group_ids: list[int],
        description: str | None = None,
        enabled: bool = True,
        dry_run: bool = False,
        confirm: bool = False,
    ) -> Any:
        body = _clean(
            {
                "name": name,
                "description": description,
                "kind": "exit",
                "cidr": None,
                "via_peer_id": via_peer_id,
                "group_ids": group_ids,
                "enabled": enabled,
            }
        )
        return write_preview_or_call(
            "POST",
            f"/api/v1/networks/{network_id}/routes",
            body,
            dry_run,
            confirm,
            steps=[reissue_step(network_id, via_peer_id)],
        )

    @server.tool(description="Create a DNS record. Requires dry_run preview and confirm=true.")
    def create_dns_record(
        network_id: int,
        name: str,
        peer_id: int | None = None,
        value: str | None = None,
        description: str | None = None,
        dry_run: bool = False,
        confirm: bool = False,
    ) -> Any:
        body = _clean(
            {
                "name": name,
                "peer_id": peer_id,
                "value": value,
                "description": description,
            }
        )
        return write_preview_or_call(
            "POST",
            f"/api/v1/networks/{network_id}/dns-records",
            body,
            dry_run,
            confirm,
        )

    @server.tool(description="Update a DNS record. Requires dry_run preview and confirm=true.")
    def update_dns_record(
        network_id: int,
        record_id: int,
        name: str | None = None,
        peer_id: int | None = None,
        value: str | None = None,
        description: str | None = None,
        dry_run: bool = False,
        confirm: bool = False,
    ) -> Any:
        body = _clean(
            {
                "name": name,
                "peer_id": peer_id,
                "value": value,
                "description": description,
            }
        )
        return write_preview_or_call(
            "PATCH",
            f"/api/v1/networks/{network_id}/dns-records/{record_id}",
            body,
            dry_run,
            confirm,
        )

    @server.tool(
        description=(
            "Update peer metadata/groups/roles. Does not revoke, delete or rotate "
            "tokens. Requires dry_run preview and confirm=true."
        )
    )
    def update_peer(
        network_id: int,
        peer_id: int,
        name: str | None = None,
        dns_name: str | None = None,
        group_ids: list[int] | None = None,
        is_lighthouse: bool | None = None,
        is_relay: bool | None = None,
        lighthouse_endpoint: str | None = None,
        dry_run: bool = False,
        confirm: bool = False,
    ) -> Any:
        body = _clean(
            {
                "name": name,
                "dns_name": dns_name,
                "group_ids": group_ids,
                "is_lighthouse": is_lighthouse,
                "is_relay": is_relay,
                "lighthouse_endpoint": lighthouse_endpoint,
            }
        )
        return write_preview_or_call(
            "PATCH",
            f"/api/v1/networks/{network_id}/peers/{peer_id}",
            body,
            dry_run,
            confirm,
        )

    @server.tool(description="Disable a peer (reversible). Requires dry_run preview and confirm=true.")
    def disable_peer(
        network_id: int,
        peer_id: int,
        dry_run: bool = False,
        confirm: bool = False,
    ) -> Any:
        return write_preview_or_call(
            "POST",
            f"/api/v1/networks/{network_id}/peers/{peer_id}/disable",
            None,
            dry_run,
            confirm,
        )

    @server.tool(description="Enable a disabled peer. Requires dry_run preview and confirm=true.")
    def enable_peer(
        network_id: int,
        peer_id: int,
        dry_run: bool = False,
        confirm: bool = False,
    ) -> Any:
        return write_preview_or_call(
            "POST",
            f"/api/v1/networks/{network_id}/peers/{peer_id}/enable",
            None,
            dry_run,
            confirm,
        )

    return server
