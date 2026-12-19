"""Scheduled, bounded retention cleanup for temporary D1 records."""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, Any

from auth_thavarshan_com.core.environment import env_value
from auth_thavarshan_com.core.observability import log_event
from auth_thavarshan_com.core.time import add_seconds, to_iso, utc_now

if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import datetime

    from auth_thavarshan_com.contracts.protocols.maintenance_repository import (
        MaintenanceRepository,
    )

logger = logging.getLogger(__name__)

SESSION_RETENTION_SECONDS = 7 * 24 * 60 * 60
TOKEN_RETENTION_SECONDS = 7 * 24 * 60 * 60
INVITATION_RETENTION_SECONDS = 30 * 24 * 60 * 60
DEAD_WEBHOOK_RETENTION_SECONDS = 90 * 24 * 60 * 60
DELIVERED_WEBHOOK_RETENTION_SECONDS = 14 * 24 * 60 * 60
CLEANUP_BATCH_SIZE = 500


def _positive_seconds(env: Any, name: str, default: int) -> int:
    """Read a positive seconds value, falling back to its safe default."""
    raw = env_value(env, name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value > 0 else default


class DatabaseMaintenanceService:
    """Apply retention policy without touching active accounts or tokens."""

    def __init__(self, repository: MaintenanceRepository, env: Any) -> None:
        """Connect the cleanup repository to Worker configuration."""
        self._repository = repository
        self._env = env

    async def cleanup(
        self, *, now_dt: datetime | None = None
    ) -> Mapping[str, int]:
        """Purge one bounded batch of stale rows from each eligible table."""
        current = now_dt or utc_now()
        rate_limit_window = _positive_seconds(
            self._env, "RATE_LIMIT_WINDOW_SECONDS", 60
        )
        lockout_window = _positive_seconds(
            self._env, "RATE_LIMIT_LOGIN_LOCKOUT_WINDOW_SECONDS", 900
        )
        stale_window = max(rate_limit_window, lockout_window)
        counts = await self._repository.purge_stale_records(
            sessions_before=to_iso(
                add_seconds(current, -SESSION_RETENTION_SECONDS)
            ),
            tokens_before=to_iso(
                add_seconds(current, -TOKEN_RETENTION_SECONDS)
            ),
            invitations_before=to_iso(
                add_seconds(current, -INVITATION_RETENTION_SECONDS)
            ),
            rate_limits_before=to_iso(add_seconds(current, -stale_window)),
            delivered_webhooks_before=to_iso(
                add_seconds(current, -DELIVERED_WEBHOOK_RETENTION_SECONDS)
            ),
            dead_webhooks_before=to_iso(
                add_seconds(current, -DEAD_WEBHOOK_RETENTION_SECONDS)
            ),
            limit=CLEANUP_BATCH_SIZE,
        )
        deleted = sum(counts.values())
        if deleted:
            log_event(
                logger,
                "database.cleanup_completed",
                fields={
                    "deleted_rows": json.dumps(dict(counts), sort_keys=True),
                    "total": deleted,
                },
            )
        else:
            logger.debug("D1 retention cleanup completed with no stale rows")
        return counts
