"""Persistence contract for fixed-window rate-limit counters.

Increments are single atomic upserts: concurrent requests cannot
lose counts or exceed the configured limit between a read and a
write.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping


class RateLimitRepository(Protocol):
    """Persistence boundary for rate-limit counters."""

    async def increment(self, key: str, *, window_start: str, now: str) -> int:
        """Atomically increment ``key`` for ``window_start``.

        Resets the count to 1 when the stored window differs from
        ``window_start``. Returns the post-increment count.
        """
        ...

    async def get(self, key: str) -> Mapping[str, Any] | None:
        """Fetch a counter row ({count, window_start}) if present."""
        ...

    async def reset(self, key: str) -> None:
        """Delete a counter row (used to clear login failures)."""
        ...
