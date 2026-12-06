"""UTC time helpers used by persistence and token expiry logic.

The database stores fixed-width ISO 8601 strings so that lexical comparison
matches chronological comparison. All helpers in this module work in UTC to
avoid depending on the host machine's local timezone.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta


def utc_now() -> datetime:
    """Return the current timezone-aware UTC time."""
    return datetime.now(UTC)


def to_iso(value: datetime) -> str:
    """Format a datetime as a fixed-width UTC ISO 8601 string.

    The trailing ``+00:00`` offset is replaced with ``Z`` to produce the
    canonical representation used by the database.
    """
    return (
        value.astimezone(UTC)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def now_iso() -> str:
    """Return the current UTC time as a fixed-width ISO 8601 string."""
    return to_iso(utc_now())


def add_seconds(value: datetime, seconds: int) -> datetime:
    """Return a datetime moved forward by a number of seconds."""
    return value + timedelta(seconds=seconds)
