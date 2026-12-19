"""Persistence contract for outbound webhook deliveries.

Deliveries live in a D1 outbox table so lifecycle events survive the
request that produced them. The scheduled handler claims due rows,
attempts delivery, and records the outcome for the next retry.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence


class WebhookRepository(Protocol):
    """Persistence boundary for webhook delivery rows."""

    async def enqueue(
        self,
        *,
        delivery_id: str,
        event_id: str,
        event_type: str,
        url: str,
        payload: str,
        now: str,
    ) -> None:
        """Insert a pending delivery due immediately."""
        ...

    async def find_due(
        self, *, now: str, limit: int
    ) -> Sequence[Mapping[str, Any]]:
        """Fetch pending deliveries whose next attempt is due, oldest first."""
        ...

    async def mark_delivered(self, delivery_id: str, *, now: str) -> None:
        """Record a successful delivery."""
        ...

    async def reschedule(
        self,
        delivery_id: str,
        *,
        attempts: int,
        next_attempt_at: str,
        error: str,
        now: str,
    ) -> None:
        """Record a failed attempt and the time of the next one."""
        ...

    async def mark_dead(
        self, delivery_id: str, *, attempts: int, error: str, now: str
    ) -> None:
        """Record a delivery that exhausted its retries."""
        ...

    async def purge_delivered(self, *, before: str, limit: int = 500) -> int:
        """Delete delivered rows older than ``before`` and return the count."""
        ...
