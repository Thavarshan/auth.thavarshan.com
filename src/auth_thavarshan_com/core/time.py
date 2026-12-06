"""UTC time helpers."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta


def utc_now() -> datetime:
    """Return the current timezone-aware UTC time."""
    return datetime.now(UTC)


def to_iso(value: datetime) -> str:
    """Format a datetime as a fixed-width UTC ISO 8601 string."""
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
