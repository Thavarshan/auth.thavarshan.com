"""Contract for the subset of a D1 prepared statement used by this service.

Cloudflare's binding exposes more methods than the application needs. This
protocol documents the exact surface repositories rely on, which keeps the
adapters small and makes the local SQLite test double straightforward to build.
"""

from __future__ import annotations

from typing import Any, Protocol


class D1Statement(Protocol):
    """The subset of a D1 prepared statement used by this service."""

    def bind(self, *params: Any) -> D1Statement:
        """Bind positional parameters to the statement.

        Args:
            *params: Values to bind, in query placeholder order.

        Returns:
            A new statement with the supplied parameters attached.
        """
        ...

    async def run(self) -> Any:
        """Execute the statement."""
        ...

    async def all(self) -> Any:
        """Execute the statement and return all rows."""
        ...

    async def first(self, column: str | None = None) -> Any:
        """Execute the statement and return the first row or column.

        Args:
            column: Optional column name to extract from the first row.

        Returns:
            The first row, a single column value, or ``None`` when empty.
        """
        ...
