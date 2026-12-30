"""API error types and unified exception handlers."""

from typing import Any, Mapping

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException as StarletteHTTPException


class ApiError(Exception):
    """Domain error rendered in the unified API error format."""

    def __init__(
        self,
        status_code: int,
        code: str,
        detail: str,
        *,
        fields: Mapping[str, str] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.code = code
        self.detail = detail
        self.fields = dict(fields) if fields else None
        self.headers = dict(headers) if headers else None


_STATUS_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    422: "validation_error",
    429: "rate_limited",
    500: "internal_error",
}

_INTEGRITY_ERRORS = {
    "ca_name_key": (
        "ca_name_conflict",
        "CA with this name already exists",
    ),
    "uq_networks_name": (
        "network_name_conflict",
        "Network with this name already exists",
    ),
    "uq_nodes_network_name": (
        "peer_name_conflict",
        "Peer with this name already exists in the network",
    ),
    "uq_nodes_network_ip": (
        "ip_conflict",
        "Peer with this IP already exists in the network",
    ),
    "uq_nodes_network_dns_name": (
        "dns_name_conflict",
        "Peer with this DNS name already exists in the network",
    ),
    "uq_groups_network_name": (
        "group_name_conflict",
        "Group with this name already exists in the network",
    ),
    "uq_setup_keys_network_name": (
        "setup_key_name_conflict",
        "Setup key with this name already exists in the network",
    ),
    "uq_policies_network_name": (
        "policy_name_conflict",
        "Policy with this name already exists in the network",
    ),
    "uq_routes_network_name": (
        "route_name_conflict",
        "Route with this name already exists in the network",
    ),
    "uq_dns_records_network_name": (
        "dns_name_conflict",
        "DNS record with this name already exists in the network",
    ),
}


def _render(
    status_code: int,
    code: str,
    detail: str,
    fields: Mapping[str, str] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    content: dict[str, Any] = {"detail": detail, "code": code}
    if fields:
        content["fields"] = dict(fields)
    return JSONResponse(
        status_code=status_code,
        content=content,
        headers=dict(headers) if headers else None,
    )


def _default_code(status_code: int) -> str:
    return _STATUS_CODES.get(status_code, "error")


def install_error_handlers(app: FastAPI) -> None:
    """Register handlers producing the error envelope from API.md."""

    @app.exception_handler(ApiError)
    async def _api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
        return _render(
            exc.status_code,
            exc.code,
            exc.detail,
            fields=exc.fields,
            headers=exc.headers,
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error_handler(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        headers = dict(exc.headers) if exc.headers else None
        code = _default_code(exc.status_code)
        if exc.status_code == 401 and headers is None:
            headers = {"WWW-Authenticate": "Bearer"}
        return _render(exc.status_code, code, str(exc.detail), headers=headers)

    @app.exception_handler(RequestValidationError)
    async def _validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        fields: dict[str, str] = {}
        for error in exc.errors():
            loc = [
                str(part)
                for part in error.get("loc", ())
                if part not in ("body", "query", "path")
            ]
            field = ".".join(loc) if loc else "_schema"
            message = str(error.get("msg", "Invalid value"))
            fields[field] = (
                f"{fields[field]}; {message}" if field in fields else message
            )
        return _render(
            422, "validation_error", "Validation failed", fields=fields
        )

    @app.exception_handler(IntegrityError)
    async def _integrity_error_handler(
        request: Request, exc: IntegrityError
    ) -> JSONResponse:
        err_str = str(exc.orig)
        for constraint, (code, detail) in _INTEGRITY_ERRORS.items():
            if constraint in err_str:
                return _render(409, code, detail)
        return _render(
            409,
            "conflict",
            "Integrity error: duplicate or invalid data",
        )
