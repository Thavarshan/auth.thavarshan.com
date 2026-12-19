"""Persistence contract for bounded removal of expired D1 records."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping


class MaintenanceRepository(Protocol):
    """Delete stale records in bounded batches and report affected rows."""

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
    ) -> Mapping[str, int]:
        """Purge rows older than the supplied retention cutoffs."""
        ...
