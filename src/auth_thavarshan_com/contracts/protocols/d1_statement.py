"""D1 prepared-statement contract."""

from __future__ import annotations

from typing import Any, Protocol


class D1Statement(Protocol):
    """The subset of a D1 prepared statement used by this service."""

    def bind(self, *params: Any) -> D1Statement:
        """Bind positional parameters to the statement."""
        ...

    async def run(self) -> Any:
        """Execute the statement."""
        ...

    async def all(self) -> Any:
        """Execute the statement and return all rows."""
        ...

    async def first(self, column: str | None = None) -> Any:
        """Execute the statement and return the first row or column."""
        ...
