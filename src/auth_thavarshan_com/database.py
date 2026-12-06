"""Cloudflare D1 access helpers and shared environment utilities."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    from fastapi import Request

MAX_CONTENT_LENGTH = 16_384


def get_env(request: Request) -> Any:
    """Return the Cloudflare Worker environment for this request."""
    env = request.scope.get("env")
    if env is None:
        raise RuntimeError("Worker environment is unavailable")
    return env


def env_value(env: Any, name: str, default: str | None = None) -> str | None:
    """Read a string value from a Worker environment binding."""
    value: Any = getattr(env, name, None)
    if value is None and isinstance(env, Mapping):
        mapping = cast("Mapping[str, Any]", env)
        value = mapping.get(name)
    if value is None:
        return default
    if not isinstance(value, str):
        value = str(value)
    value = value.strip()
    return value or default


def get_db(request: Request) -> Any:
    """Return the D1 binding for this request."""
    env = get_env(request)
    db: Any = getattr(env, "DB", None)
    if db is None and isinstance(env, Mapping):
        mapping = cast("Mapping[str, Any]", env)
        db = mapping.get("DB")
    if db is None:
        raise RuntimeError("D1 binding DB is unavailable")
    return db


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


def to_python(value: Any) -> Any:
    """Convert a Pyodide JavaScript proxy into a Python object when needed."""
    if value is None:
        return None
    converter = getattr(value, "to_py", None)
    if callable(converter):
        return converter()
    return value


def _prepare(db: Any, query: str, params: Sequence[Any]) -> Any:
    statement = db.prepare(query)
    if params:
        statement = statement.bind(*params)
    return statement


async def fetch_one(
    db: Any, query: str, params: Sequence[Any] = ()
) -> dict[str, Any] | None:
    """Execute a query and return the first row, if any."""
    row = await _prepare(db, query, params).first()
    row = to_python(row)
    if row is None:
        return None
    return dict(row)


async def fetch_all(
    db: Any, query: str, params: Sequence[Any] = ()
) -> list[dict[str, Any]]:
    """Execute a query and return every row."""
    result = await _prepare(db, query, params).all()
    rows = to_python(getattr(result, "results", []))
    return [dict(row) for row in rows]


async def execute(db: Any, query: str, params: Sequence[Any] = ()) -> Any:
    """Execute a statement and return the raw D1 result."""
    return await _prepare(db, query, params).run()


async def execute_batch(db: Any, statements: Sequence[Any]) -> list[Any]:
    """Execute prepared statements atomically in one D1 batch."""
    results = await db.batch(list(statements))
    return list(to_python(results))


def result_changes(result: Any) -> int:
    """Return the number of rows changed by a D1 result."""
    meta = to_python(getattr(result, "meta", None))
    if isinstance(meta, Mapping):
        mapping = cast("Mapping[str, Any]", meta)
        return int(mapping.get("changes", 0))
    return 0
