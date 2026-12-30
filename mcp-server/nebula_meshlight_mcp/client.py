"""Minimal NML REST API client used by the MCP server."""

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

MCP_SOURCE_HEADER = "X-NML-Source"
MCP_SOURCE_VALUE = "mcp"


class NMLError(Exception):
    """NML API error with a stable status/code envelope."""

    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(f"NML API error {status} ({code}): {detail}")
        self.status = status
        self.code = code
        self.detail = detail


class NMLClient:
    """Synchronous NML API client; tools run in worker threads via MCP SDK."""

    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        timeout: float = 30.0,
        user_agent: str = "nebula-meshlight-mcp/0.1.0",
    ) -> None:
        if not token:
            raise ValueError("NML_API_TOKEN is required")
        if not base_url:
            raise ValueError("NML_URL is required")
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout
        self.user_agent = user_agent

    def request(
        self,
        method: str,
        path: str,
        *,
        json_body: Any = None,
        params: dict[str, Any] | None = None,
    ) -> Any:
        url = self.base_url + path
        if params:
            query: dict[str, str] = {}
            for key, value in params.items():
                if value is None:
                    continue
                if isinstance(value, bool):
                    query[key] = "true" if value else "false"
                else:
                    query[key] = str(value)
            if query:
                url += "?" + urllib.parse.urlencode(query)
        data = None
        headers = {
            "Accept": "application/json",
            "Authorization": f"Bearer {self.token}",
            MCP_SOURCE_HEADER: MCP_SOURCE_VALUE,
            "User-Agent": self.user_agent,
        }
        if json_body is not None:
            data = json.dumps(json_body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            url, data=data, headers=headers, method=method.upper()
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read()
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            code = "error"
            detail = f"HTTP {exc.code}"
            try:
                payload = json.loads(raw.decode("utf-8"))
                code = str(payload.get("code") or code)
                detail = str(payload.get("detail") or detail)
            except Exception:  # noqa: BLE001
                if raw:
                    detail = raw.decode("utf-8", errors="replace")[:500]
            raise NMLError(exc.code, code, detail) from exc
        except urllib.error.URLError as exc:
            raise NMLError(0, "connection_error", str(exc.reason)) from exc
        if not raw:
            return None
        try:
            return json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise NMLError(0, "invalid_response", "NML returned invalid JSON") from exc

    def get(self, path: str, *, params: dict[str, Any] | None = None) -> Any:
        return self.request("GET", path, params=params)

    def post(self, path: str, *, json_body: Any = None) -> Any:
        return self.request("POST", path, json_body=json_body)

    def patch(self, path: str, *, json_body: Any = None) -> Any:
        return self.request("PATCH", path, json_body=json_body)

    def delete(self, path: str) -> Any:
        return self.request("DELETE", path)
