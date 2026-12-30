"""Peer presence computation based on heartbeats and lighthouse probes."""

from datetime import datetime, timedelta, timezone

DEFAULT_INTERVAL_SECONDS = 15
MIN_INTERVAL_SECONDS = 5
MAX_INTERVAL_SECONDS = 3600
OFFLINE_MULTIPLIER = 10
RE_ENROLL_AFTER = timedelta(hours=24)
LIGHTHOUSE_FRESH_MIN_SECONDS = 90

Presence = str


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def normalize_interval(
    value: int | None, fallback: int = DEFAULT_INTERVAL_SECONDS
) -> int:
    if value is None or value <= 0:
        value = fallback if fallback and fallback > 0 else DEFAULT_INTERVAL_SECONDS
    return max(MIN_INTERVAL_SECONDS, min(MAX_INTERVAL_SECONDS, int(value)))


def lighthouse_report_fresh(
    checked_at: datetime | None,
    interval_seconds: int | None,
    now: datetime | None = None,
    fallback_interval: int = DEFAULT_INTERVAL_SECONDS,
) -> bool:
    if checked_at is None:
        return False
    now = _as_utc(now or datetime.now(timezone.utc))
    interval = normalize_interval(interval_seconds, fallback_interval)
    max_age = max(2 * interval, LIGHTHOUSE_FRESH_MIN_SECONDS)
    age = (now - _as_utc(checked_at)).total_seconds()
    return 0 <= age <= max_age


def presence_state(
    last_seen: datetime | None,
    interval_seconds: int | None = None,
    lighthouse_reachable: bool | None = None,
    lighthouse_checked_at: datetime | None = None,
    *,
    now: datetime | None = None,
    fallback_interval: int = DEFAULT_INTERVAL_SECONDS,
) -> Presence:
    """Return active, idle, offline, re-enroll or unknown."""
    now = _as_utc(now or datetime.now(timezone.utc))
    interval = normalize_interval(interval_seconds, fallback_interval)
    if lighthouse_reachable is True and lighthouse_report_fresh(
        lighthouse_checked_at, interval_seconds, now, fallback_interval
    ):
        return "active"
    if last_seen is None:
        return "unknown"
    age = (now - _as_utc(last_seen)).total_seconds()
    if age < 0:
        age = 0
    if age <= interval:
        return "active"
    if age < interval * OFFLINE_MULTIPLIER:
        return "idle"
    if age <= RE_ENROLL_AFTER.total_seconds():
        return "offline"
    return "re-enroll"


def is_online(
    last_seen: datetime | None,
    interval_seconds: int | None = None,
    lighthouse_reachable: bool | None = None,
    lighthouse_checked_at: datetime | None = None,
    *,
    now: datetime | None = None,
    fallback_interval: int = DEFAULT_INTERVAL_SECONDS,
) -> bool:
    return (
        presence_state(
            last_seen,
            interval_seconds,
            lighthouse_reachable,
            lighthouse_checked_at,
            now=now,
            fallback_interval=fallback_interval,
        )
        == "active"
    )
