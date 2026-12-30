"""Audit event recording and listing."""

import logging
from typing import Any

from sqlalchemy.orm import Session

from app import models
from app.utils.request_context import get_request_source

logger = logging.getLogger(__name__)

_SENSITIVE_KEY_PARTS = (
    "secret",
    "password",
    "token",
    "private",
    "cert",
    "setup_key",
)


def _sanitize(details: Any) -> Any:
    if isinstance(details, dict):
        clean: dict[str, Any] = {}
        for key, value in details.items():
            lower = str(key).lower()
            if any(part in lower for part in _SENSITIVE_KEY_PARTS):
                continue
            clean[key] = _sanitize(value)
        return clean
    if isinstance(details, list):
        return [_sanitize(item) for item in details]
    return details


def record_event(
    db: Session,
    *,
    action: str,
    object_type: str,
    object_id: int | None = None,
    network_id: int | None = None,
    details: dict[str, Any] | None = None,
    user: models.User | None = None,
    username: str | None = None,
) -> None:
    """Persist an audit event; failures must not break the main operation."""
    source = get_request_source()
    if source:
        details = dict(details or {})
        details.setdefault("source", source)
    event = models.AuditEvent(
        user_id=user.id if user else None,
        username=username or (user.username if user else None),
        action=action,
        object_type=object_type,
        object_id=object_id,
        network_id=network_id,
        details=_sanitize(details) if details is not None else None,
    )
    try:
        db.add(event)
        db.commit()
    except Exception:  # noqa: BLE001
        logger.exception("Failed to write audit event %s", action)
        db.rollback()


def list_events(
    db: Session,
    *,
    limit: int,
    offset: int,
    network_id: int | None = None,
    action: str | None = None,
    object_type: str | None = None,
    username: str | None = None,
) -> tuple[list[models.AuditEvent], int]:
    query = db.query(models.AuditEvent)
    if network_id is not None:
        query = query.filter(models.AuditEvent.network_id == network_id)
    if action:
        query = query.filter(models.AuditEvent.action == action)
    if object_type:
        query = query.filter(models.AuditEvent.object_type == object_type)
    if username:
        query = query.filter(models.AuditEvent.username == username)
    total = query.count()
    items = (
        query.order_by(
            models.AuditEvent.created_at.desc(), models.AuditEvent.id.desc()
        )
        .offset(offset)
        .limit(limit)
        .all()
    )
    return items, total
