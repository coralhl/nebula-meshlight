"""Tests for the Nebula Meshlight MCP server and API client."""

import json
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import anyio
import pytest
from mcp.client.session import ClientSession
from mcp.server.mcpserver.exceptions import ToolError
from mcp.shared.memory import create_client_server_memory_streams

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from nebula_meshlight_mcp.__main__ import BearerAuthMiddleware
from nebula_meshlight_mcp.client import NMLClient, NMLError
from nebula_meshlight_mcp.server import create_server


class FakeNML:
    def __init__(self):
        self.calls = []
        self.responses = {}

    def request(self, method, path, *, json_body=None, params=None):
        self.calls.append((method, path, json_body, params))
        key = (method, path)
        if key in self.responses:
            value = self.responses[key]
            if callable(value):
                return value(json_body, params)
            return value
        if method == "GET":
            if path.endswith("/config"):
                return {
                    "state_version": 3,
                    "state_hash": "sha256:" + "a" * 64,
                    "nebula_config": "pki: {}",
                    "cert": "PUBLIC-CERT",
                    "ca_crt": "PUBLIC-CA",
                    "dns": {"role": "disabled"},
                    "os": {},
                }
            if path.endswith("/peers"):
                return {
                    "items": [
                        {
                            "name": "laptop-1",
                            "ip": "10.50.0.2",
                            "status": "active",
                            "presence": "active",
                            "agent_status": "ok",
                            "os": "linux",
                            "arch": "amd64",
                            "drift_detected": False,
                        }
                    ],
                    "total": 1,
                }
            if path.endswith("/status"):
                return {
                    "network_id": 1,
                    "state_version": 3,
                    "peers": {"total": 1, "online": 1, "offline": 0, "by_os": {"linux": 1}},
                }
            if path == "/api/v1/networks/1":
                return {"id": 1, "name": "office", "cidr": "10.50.0.0/16", "state_version": 3, "dns_domain": "office.nebula"}
            if path.endswith("/peers/2"):
                return {
                    "id": 2,
                    "name": "laptop-1",
                    "ip": "10.50.0.2",
                    "dns_name": "laptop-1",
                    "status": "active",
                    "presence": "active",
                    "agent_status": "ok",
                    "agent_version": "0.7.0",
                    "os": "linux",
                    "arch": "amd64",
                    "os_version": "Arch Linux",
                    "kernel_version": "7.3.9-arch1-1",
                    "group_ids": [1],
                    "drift_detected": False,
                }
            return {"path": path}
        if method in ("POST", "PATCH", "DELETE"):
            return {"ok": True, "path": path, "body": json_body}
        return None

    def get(self, path, *, params=None):
        return self.request("GET", path, params=params)

    def post(self, path, *, json_body=None):
        return self.request("POST", path, json_body=json_body)

    def patch(self, path, *, json_body=None):
        return self.request("PATCH", path, json_body=json_body)

    def delete(self, path):
        return self.request("DELETE", path)


def _result_json(result):
    return json.loads(result.content[0].text)


def test_nml_client_sends_headers_and_parses_errors():
    captured = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            captured["path"] = self.path
            captured["auth"] = self.headers.get("Authorization")
            captured["source"] = self.headers.get("X-NML-Source")
            if self.path.startswith("/api/v1/forbidden"):
                body = json.dumps({"detail": "Forbidden", "code": "forbidden"}).encode()
                self.send_response(403)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            body = json.dumps({"items": [], "query": self.path}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        client = NMLClient(base, "nml_pat_secret")
        data = client.get("/api/v1/networks", params={"limit": 10, "revoked": True, "skip": None})
        assert data["items"] == []
        assert "limit=10" in data["query"] and "revoked=true" in data["query"]
        assert captured["auth"] == "Bearer nml_pat_secret"
        assert captured["source"] == "mcp"
        with pytest.raises(NMLError) as exc_info:
            client.get("/api/v1/forbidden")
        assert exc_info.value.status == 403
        assert exc_info.value.code == "forbidden"
    finally:
        server.shutdown()
        server.server_close()


def test_read_tools_resources_and_protocol():
    fake = FakeNML()
    server = create_server(fake, enable_writes=False)

    async def scenario():
        tools = await server.list_tools()
        names = {tool.name for tool in tools}
        assert {"list_networks", "list_peers", "get_network_status", "get_backup_status"} <= names
        assert "create_group" not in names
        assert "delete_network" not in names

        result = await server.call_tool("list_networks", {})
        assert result.is_error is False
        assert _result_json(result)["path"] == "/api/v1/networks"

        config = await server.call_tool("get_peer_config", {"network_id": 1, "peer_id": 2})
        config_body = _result_json(config)
        assert "cert" not in config_body and "ca_crt" not in config_body
        assert config_body["nebula_config"] == "pki: {}"

        resources = await server.list_resources()
        assert any(str(r.uri) == "nml://docs/reference" for r in resources)
        templates = await server.list_resource_templates()
        assert any(t.uri_template == "nml://network/{network_id}/overview" for t in templates)
        docs = await server.read_resource("nml://docs/reference")
        assert "step-up" in docs[0].content.lower()
        overview = await server.read_resource("nml://network/1/overview")
        assert "laptop-1" in overview[0].content and "linux/amd64" in overview[0].content
        peer_card = await server.read_resource("nml://network/1/peer/2")
        assert "Arch Linux" in peer_card[0].content

        # Protocol handshake initialize / tools/list / tools/call / resources/read
        async with create_client_server_memory_streams() as (client_streams, server_streams):
            async with anyio.create_task_group() as tg:
                async def run_server():
                    await server._lowlevel_server.run(
                        *server_streams,
                        server._lowlevel_server.create_initialization_options(),
                    )

                tg.start_soon(run_server)
                async with ClientSession(*client_streams) as session:
                    init = await session.initialize()
                    assert init.server_info.name == "nebula-meshlight"
                    listed = await session.list_tools()
                    assert len(listed.tools) == len(names)
                    called = await session.call_tool("get_current_user", {})
                    assert called.is_error is False
                    read = await session.read_resource("nml://docs/reference")
                    assert read.contents
                tg.cancel_scope.cancel()

    anyio.run(scenario)
    assert all(call[0] == "GET" for call in fake.calls)


def test_write_tools_require_preview_and_confirm():
    fake = FakeNML()
    server = create_server(fake, enable_writes=True)

    async def scenario():
        names = {tool.name for tool in await server.list_tools()}
        assert {"create_group", "create_resource", "create_exit_node", "update_peer", "disable_peer"} <= names
        # Sensitive/secret-bearing operations are intentionally absent.
        for forbidden in (
            "delete_network",
            "delete_ca",
            "revoke_peer",
            "purge_peer",
            "rotate_peer_token",
            "create_setup_key",
            "create_invitation",
            "import_backup",
            "update_settings",
        ):
            assert forbidden not in names

        with pytest.raises(ToolError):
            await server.call_tool("create_group", {"network_id": 1, "name": "servers"})
        assert fake.calls == []

        preview = await server.call_tool(
            "create_group",
            {"network_id": 1, "name": "servers", "dry_run": True},
        )
        assert preview.is_error is False
        preview_body = _result_json(preview)
        assert preview_body["dry_run"] is True
        assert preview_body["method"] == "POST"
        assert fake.calls == []

        applied = await server.call_tool(
            "create_group",
            {"network_id": 1, "name": "servers", "confirm": True},
        )
        assert applied.is_error is False
        assert fake.calls[-1][0:2] == ("POST", "/api/v1/networks/1/groups")
        assert fake.calls[-1][2] == {"name": "servers"}

        fake.calls.clear()
        preview_resource = await server.call_tool(
            "create_resource",
            {
                "network_id": 1,
                "name": "lan",
                "kind": "cidr",
                "value": "192.168.10.0/24",
                "via_peer_id": 5,
                "dry_run": True,
            },
        )
        preview_resource_body = _result_json(preview_resource)
        assert preview_resource_body["next_steps"][0]["path"] == "/api/v1/networks/1/peers/5/reissue-cert"
        assert fake.calls == []

        created = await server.call_tool(
            "create_resource",
            {
                "network_id": 1,
                "name": "lan",
                "kind": "cidr",
                "value": "192.168.10.0/24",
                "via_peer_id": 5,
                "confirm": True,
            },
        )
        assert created.is_error is False
        paths = [(method, path) for method, path, _, _ in fake.calls]
        assert paths == [
            ("POST", "/api/v1/networks/1/resources"),
            ("POST", "/api/v1/networks/1/peers/5/reissue-cert"),
        ]

        fake.calls.clear()
        await server.call_tool(
            "create_exit_node",
            {
                "network_id": 1,
                "name": "internet",
                "via_peer_id": 5,
                "group_ids": [2],
                "confirm": True,
            },
        )
        paths = [(method, path) for method, path, _, _ in fake.calls]
        assert paths == [
            ("POST", "/api/v1/networks/1/routes"),
            ("POST", "/api/v1/networks/1/peers/5/reissue-cert"),
        ]
        assert fake.calls[0][2]["kind"] == "exit"
        assert fake.calls[0][2].get("cidr") is None

        fake.calls.clear()
        await server.call_tool(
            "update_peer",
            {"network_id": 1, "peer_id": 2, "group_ids": [3], "confirm": True},
        )
        assert fake.calls[-1][0:2] == ("PATCH", "/api/v1/networks/1/peers/2")
        assert fake.calls[-1][2] == {"group_ids": [3]}

    anyio.run(scenario)


def test_streamable_http_auth_middleware():
    calls = []

    async def app(scope, receive, send):
        calls.append(scope["path"])
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    async def scenario():
        responses = []

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            responses.append(message)

        middleware = BearerAuthMiddleware(app, "secret-token")
        await middleware(
            {"type": "http", "path": "/mcp", "headers": []},
            receive,
            send,
        )
        assert responses[0]["status"] == 401
        assert calls == []

        responses.clear()
        await middleware(
            {
                "type": "http",
                "path": "/mcp",
                "headers": [(b"authorization", b"Bearer secret-token")],
            },
            receive,
            send,
        )
        assert responses[0]["status"] == 200
        assert calls == ["/mcp"]

    anyio.run(scenario)
