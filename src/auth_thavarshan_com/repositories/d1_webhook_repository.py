"""D1 persistence adapter for the webhook outbox."""

from __future__ import annotations

from typing import TYPE_CHECKING

from auth_thavarshan_com.db.d1 import execute, fetch_all, result_changes

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from typing import Any

    from auth_thavarshan_com.contracts.protocols.database import Database


class D1WebhookRepository:
    """Store and claim outbound webhook deliveries using Cloudflare D1."""

    def __init__(self, db: Database) -> None:
        self._db = db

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
        """Insert a pending delivery due at ``now``."""
        await execute(
            self._db,
            "INSERT INTO webhook_deliveries (id, event_id, event_type, url,"
            " payload, status, attempts, next_attempt_at, created_at,"
            " updated_at) VALUES (?, ?, ?, ?, ?, 'pending', 0, ?, ?, ?)",
            (delivery_id, event_id, event_type, url, payload, now, now, now),
        )

    async def find_due(
        self, *, now: str, limit: int
    ) -> Sequence[Mapping[str, Any]]:
        """Return due pending deliveries, oldest due first."""
        return await fetch_all(
            self._db,
            "SELECT id, event_id, event_type, url, payload, attempts"
            " FROM webhook_deliveries"
            " WHERE status = 'pending' AND next_attempt_at <= ?"
            " ORDER BY next_attempt_at, created_at LIMIT ?",
            (now, limit),
        )

    async def mark_delivered(self, delivery_id: str, *, now: str) -> None:
        """Mark a delivery delivered at ``now``."""
        await execute(
            self._db,
            "UPDATE webhook_deliveries SET status = 'delivered',"
            " delivered_at = ?, last_error = NULL, updated_at = ?"
            " WHERE id = ?",
            (now, now, delivery_id),
        )

    async def reschedule(
        self,
        delivery_id: str,
        *,
        attempts: int,
        next_attempt_at: str,
        error: str,
        now: str,
    ) -> None:
        """Record a failed attempt and when the next one is due."""
        await execute(
            self._db,
            "UPDATE webhook_deliveries SET attempts = ?,"
            " next_attempt_at = ?, last_error = ?, updated_at = ?"
            " WHERE id = ?",
            (attempts, next_attempt_at, error, now, delivery_id),
        )

    async def mark_dead(
        self, delivery_id: str, *, attempts: int, error: str, now: str
    ) -> None:
        """Mark a delivery dead after exhausting its retries."""
        await execute(
            self._db,
            "UPDATE webhook_deliveries SET status = 'dead', attempts = ?,"
            " last_error = ?, updated_at = ? WHERE id = ?",
            (attempts, error, now, delivery_id),
        )

    async def purge_delivered(self, *, before: str, limit: int = 500) -> int:
        """Delete delivered rows older than ``before``."""
        result = await execute(
            self._db,
            "DELETE FROM webhook_deliveries WHERE id IN ("
            " SELECT id FROM webhook_deliveries"
            " WHERE status = 'delivered' AND delivered_at < ?"
            " LIMIT ?"
            ")",
            (before, limit),
        )
        return result_changes(result)
