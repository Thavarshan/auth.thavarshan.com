"""D1 persistence adapter for fixed-window rate-limit counters."""

from __future__ import annotations

from typing import TYPE_CHECKING

from auth_thavarshan_com.db.d1 import execute, fetch_one

if TYPE_CHECKING:
    from collections.abc import Mapping
    from typing import Any

    from auth_thavarshan_com.contracts.protocols.database import Database


class D1RateLimitRepository:
    """Store rate-limit counters using atomic D1 upserts."""

    def __init__(self, db: Database) -> None:
        """Store the D1 binding used by this repository."""
        self._db = db

    async def increment(self, key: str, *, window_start: str, now: str) -> int:
        """Atomically increment and return the post-increment count.

        The ``CASE`` resets counts for stale windows.
        One statement handles concurrency without a separate read or write.
        """
        row = await fetch_one(
            self._db,
            "INSERT INTO rate_limit_counters"
            " (key, window_start, count, updated_at)"
            " VALUES (?, ?, 1, ?)"
            " ON CONFLICT(key) DO UPDATE SET"
            " count = CASE"
            "   WHEN rate_limit_counters.window_start"
            "     = excluded.window_start"
            "   THEN rate_limit_counters.count + 1"
            "   ELSE 1"
            " END,"
            " window_start = excluded.window_start,"
            " updated_at = excluded.updated_at"
            " RETURNING count",
            (key, window_start, now),
        )
        return int(row["count"]) if row is not None else 0

    async def get(self, key: str) -> Mapping[str, Any] | None:
        """Fetch one counter row by key."""
        return await fetch_one(
            self._db,
            "SELECT key, window_start, count FROM rate_limit_counters"
            " WHERE key = ?",
            (key,),
        )

    async def reset(self, key: str) -> None:
        """Delete a counter row."""
        await execute(
            self._db, "DELETE FROM rate_limit_counters WHERE key = ?", (key,)
        )
