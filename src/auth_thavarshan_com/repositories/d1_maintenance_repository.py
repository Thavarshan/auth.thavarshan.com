"""D1 adapter for bounded cleanup of expired authentication data."""

from __future__ import annotations

from typing import TYPE_CHECKING

from auth_thavarshan_com.db.d1 import execute_batch, result_changes

if TYPE_CHECKING:
    from auth_thavarshan_com.contracts.protocols.database import Database


class D1MaintenanceRepository:
    """Delete stale D1 rows without unbounded table-wide mutations."""

    def __init__(self, db: Database) -> None:
        """Store the D1 binding used by this repository."""
        self._db = db

    async def purge_stale_records(
        self,
        *,
        sessions_before: str,
        tokens_before: str,
        invitations_before: str,
        rate_limits_before: str,
        delivered_webhooks_before: str,
        dead_webhooks_before: str,
        limit: int,
    ) -> dict[str, int]:
        """Delete at most ``limit`` stale rows from each eligible table."""
        statements = [
            self._db.prepare(
                "DELETE FROM sessions WHERE id IN ("
                "SELECT id FROM sessions WHERE expires_at <= ? LIMIT ?)"
            ).bind(sessions_before, limit),
            self._db.prepare(
                "DELETE FROM email_verification_tokens WHERE id IN ("
                "SELECT id FROM email_verification_tokens "
                "WHERE expires_at <= ? LIMIT ?)"
            ).bind(tokens_before, limit),
            self._db.prepare(
                "DELETE FROM email_change_requests WHERE id IN ("
                "SELECT id FROM email_change_requests "
                "WHERE expires_at <= ? LIMIT ?)"
            ).bind(tokens_before, limit),
            self._db.prepare(
                "DELETE FROM invitations WHERE id IN ("
                "SELECT id FROM invitations "
                "WHERE used_at IS NOT NULL AND used_at <= ? LIMIT ?)"
            ).bind(invitations_before, limit),
            self._db.prepare(
                "DELETE FROM rate_limit_counters WHERE key IN ("
                "SELECT key FROM rate_limit_counters "
                "WHERE window_start < ? LIMIT ?)"
            ).bind(rate_limits_before, limit),
            self._db.prepare(
                "DELETE FROM webhook_deliveries WHERE id IN ("
                "SELECT id FROM webhook_deliveries "
                "WHERE status = 'delivered' AND delivered_at < ? LIMIT ?)"
            ).bind(delivered_webhooks_before, limit),
            self._db.prepare(
                "DELETE FROM webhook_deliveries WHERE id IN ("
                "SELECT id FROM webhook_deliveries "
                "WHERE status = 'dead' AND updated_at <= ? LIMIT ?)"
            ).bind(dead_webhooks_before, limit),
        ]
        results = await execute_batch(self._db, statements)
        return {
            "sessions": result_changes(results[0]),
            "verification_tokens": result_changes(results[1]),
            "email_change_requests": result_changes(results[2]),
            "accepted_invitations": result_changes(results[3]),
            "rate_limit_counters": result_changes(results[4]),
            "delivered_webhooks": result_changes(results[5]),
            "dead_webhooks": result_changes(results[6]),
        }
