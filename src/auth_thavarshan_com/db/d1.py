"""Cloudflare D1 access helpers."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    from auth_thavarshan_com.contracts.protocols.d1_statement import (
        D1Statement,
    )
    from auth_thavarshan_com.contracts.protocols.database import Database


def to_python(value: Any) -> Any:
    """Convert a Pyodide JavaScript proxy into a Python object when needed."""
    if value is None:
        return None
    converter = getattr(value, "to_py", None)
    if callable(converter):
        return converter()
    return value


def _prepare(db: Database, query: str, params: Sequence[Any]) -> D1Statement:
    statement = db.prepare(query)
    if params:
        statement = statement.bind(*params)
    return statement


async def fetch_one(
    db: Database, query: str, params: Sequence[Any] = ()
) -> dict[str, Any] | None:
    """Execute a query and return the first row, if any."""
    row = await _prepare(db, query, params).first()
    row = to_python(row)
    if row is None:
        return None
    return dict(row)


async def fetch_all(
    db: Database, query: str, params: Sequence[Any] = ()
) -> list[dict[str, Any]]:
    """Execute a query and return every row."""
    result = await _prepare(db, query, params).all()
    rows = to_python(getattr(result, "results", []))
    return [dict(row) for row in rows]


async def execute(db: Database, query: str, params: Sequence[Any] = ()) -> Any:
    """Execute a statement and return the raw D1 result."""
    return await _prepare(db, query, params).run()


async def execute_batch(
    db: Database, statements: Sequence[D1Statement]
) -> list[Any]:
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
