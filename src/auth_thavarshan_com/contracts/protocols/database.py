"""D1 database contract."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from auth_thavarshan_com.contracts.protocols.d1_statement import (
        D1Statement,
    )


class Database(Protocol):
    """The D1 binding surface used by repositories."""

    def prepare(self, query: str) -> D1Statement:
        """Prepare a SQL statement."""
        ...

    async def batch(self, statements: Sequence[D1Statement]) -> Sequence[Any]:
        """Execute prepared statements atomically."""
        ...

    async def exec(self, sql: str) -> Mapping[str, Any]:
        """Execute one or more SQL statements."""
        ...
