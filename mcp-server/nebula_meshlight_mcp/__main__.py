"""Entrypoint for the Nebula Meshlight MCP server."""

import os
import secrets
import sys

from .client import NMLClient
from .server import create_server


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


class BearerAuthMiddleware:
    """ASGI middleware requiring a bearer token for Streamable HTTP transport."""

    def __init__(self, app, token: str):
        self.app = app
        self.token = token

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            headers = {
                key.decode("latin-1").lower(): value.decode("latin-1")
                for key, value in scope.get("headers", [])
            }
            expected = f"Bearer {self.token}"
            actual = headers.get("authorization", "")
            if not secrets.compare_digest(actual, expected):
                await send(
                    {
                        "type": "http.response.start",
                        "status": 401,
                        "headers": [
                            (b"content-type", b"application/json"),
                            (b"www-authenticate", b"Bearer"),
                        ],
                    }
                )
                await send(
                    {
                        "type": "http.response.body",
                        "body": b'{"detail":"Unauthorized","code":"unauthorized"}',
                    }
                )
                return
        await self.app(scope, receive, send)


def main() -> None:
    base_url = os.environ.get("NML_URL", "").strip()
    token = os.environ.get("NML_API_TOKEN", "").strip()
    if not base_url or not token:
        print("NML_URL and NML_API_TOKEN are required", file=sys.stderr)
        raise SystemExit(2)
    enable_writes = _env_flag("NML_MCP_ENABLE_WRITES")
    client = NMLClient(base_url, token)
    server = create_server(client, enable_writes=enable_writes)
    transport = os.environ.get("NML_MCP_TRANSPORT", "stdio").strip().lower()
    if transport == "stdio":
        server.run()
        return
    if transport in {"streamable-http", "streamable_http", "http"}:
        import uvicorn
        from mcp.server.transport_security import TransportSecuritySettings

        host = os.environ.get("NML_MCP_HOST", "127.0.0.1")
        port = int(os.environ.get("NML_MCP_PORT", "8765"))
        path = os.environ.get("NML_MCP_PATH", "/mcp")
        http_token = os.environ.get("NML_MCP_HTTP_TOKEN", "").strip() or token
        app = server.streamable_http_app(
            streamable_http_path=path,
            host=host,
            transport_security=TransportSecuritySettings(
                enable_dns_rebinding_protection=False
            ),
        )
        uvicorn.run(BearerAuthMiddleware(app, http_token), host=host, port=port)
        return
    print(f"Unsupported NML_MCP_TRANSPORT: {transport}", file=sys.stderr)
    raise SystemExit(2)


if __name__ == "__main__":
    main()
