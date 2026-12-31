"""Audit event recording and listing."""

import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import String, cast, or_
from sqlalchemy.orm import Session

from app import models
from app.errors import ApiError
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
_AUTH_ACTIONS = ("auth.login", "auth.step_up")


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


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
    q: str | None = None,
    changes_only: bool = False,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
) -> tuple[list[models.AuditEvent], int]:
    from_utc = _as_utc(date_from) if date_from is not None else None
    to_utc = _as_utc(date_to) if date_to is not None else None
    if from_utc is not None and to_utc is not None and from_utc > to_utc:
        raise ApiError(
            422,
            "invalid_date_range",
            "date_from must be less than or equal to date_to",
        )

    query = db.query(models.AuditEvent)
    if network_id is not None:
        query = query.filter(models.AuditEvent.network_id == network_id)
    if action:
        query = query.filter(models.AuditEvent.action == action)
    if object_type:
        query = query.filter(models.AuditEvent.object_type == object_type)
    if username:
        query = query.filter(models.AuditEvent.username == username)
    if q and q.strip():
        pattern = f"%{_escape_like(q.strip())}%"
        query = query.filter(
            or_(
                models.AuditEvent.username.ilike(pattern, escape="\\"),
                models.AuditEvent.action.ilike(pattern, escape="\\"),
                models.AuditEvent.object_type.ilike(pattern, escape="\\"),
                cast(models.AuditEvent.details, String).ilike(
                    pattern, escape="\\"
                ),
            )
        )
    if changes_only:
        query = query.filter(models.AuditEvent.action.notin_(_AUTH_ACTIONS))
    if from_utc is not None:
        query = query.filter(models.AuditEvent.created_at >= from_utc)
    if to_utc is not None:
        query = query.filter(models.AuditEvent.created_at <= to_utc)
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


def list_filter_options(db: Session) -> dict[str, list[str]]:
    action_rows = (
        db.query(models.AuditEvent.action)
        .filter(models.AuditEvent.action.isnot(None))
        .distinct()
        .all()
    )
    object_type_rows = (
        db.query(models.AuditEvent.object_type)
        .filter(models.AuditEvent.object_type.isnot(None))
        .distinct()
        .all()
    )
    username_rows = (
        db.query(models.AuditEvent.username)
        .filter(
            models.AuditEvent.username.isnot(None),
            models.AuditEvent.username != "",
        )
        .distinct()
        .all()
    )
    return {
        "actions": sorted({row[0] for row in action_rows if row[0] is not None}),
        "object_types": sorted(
            {row[0] for row in object_type_rows if row[0] is not None}
        ),
        "usernames": sorted({row[0] for row in username_rows if row[0]}),
    }
