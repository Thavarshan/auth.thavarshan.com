"""Small helpers around the Cloudflare D1 binding.

Repositories depend on these functions instead of importing D1-specific types
directly. That keeps SQL execution, result conversion, and batch behavior in one
place and makes the repositories straightforward to test with the local SQLite
adapter.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    from auth_thavarshan_com.contracts.protocols.d1_statement import (
        D1Statement,
    )
    from auth_thavarshan_com.contracts.protocols.database import Database


def to_python(value: Any) -> Any:
    """Convert a Pyodide JavaScript proxy into a Python object when needed.

    Cloudflare's Python runtime may return JavaScript proxies rather than plain
    Python values. Those proxies expose a ``to_py`` method; ordinary Python
    objects are returned unchanged.
    """
    if value is None:
        return None

    converter = getattr(value, "to_py", None)
    if callable(converter):
        return converter()

    return value


def _prepare(db: Database, query: str, params: Sequence[Any]) -> D1Statement:
    """Prepare a statement and bind parameters when any were supplied."""
    statement = db.prepare(query)

    # D1 rejects ``bind()`` with an empty argument list on some runtimes, so
    # only bind when the caller actually provided values.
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
    """Execute prepared statements atomically in one D1 batch.

    D1 runs a batch inside a transaction. Callers use this for invariants that
    must succeed or fail together, such as consuming a token and verifying the
    matching user.
    """
    results = await db.batch(list(statements))
    return list(to_python(results))


def result_changes(result: Any) -> int:
    """Return the number of rows changed by a D1 result."""
    meta = to_python(getattr(result, "meta", None))

    if isinstance(meta, Mapping):
        mapping = cast("Mapping[str, Any]", meta)
        return int(mapping.get("changes", 0))

    return 0
