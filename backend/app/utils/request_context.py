"""Per-request metadata propagated to audit events."""

from contextvars import ContextVar

_request_source: ContextVar[str | None] = ContextVar(
    "request_source", default=None
)


def set_request_source(value: str | None):
    return _request_source.set(value)


def reset_request_source(token) -> None:
    _request_source.reset(token)


def get_request_source() -> str | None:
    return _request_source.get()
