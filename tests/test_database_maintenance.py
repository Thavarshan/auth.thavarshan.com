"""Scheduled D1 retention-cleanup tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from auth_thavarshan_com.repositories.d1_maintenance_repository import (
    D1MaintenanceRepository,
)
from auth_thavarshan_com.repositories.d1_user_repository import D1UserRepository
from auth_thavarshan_com.services.database_maintenance import (
    DatabaseMaintenanceService,
)


def _timestamp(value: datetime) -> str:
    return value.isoformat(timespec="milliseconds").replace("+00:00", "Z")


async def _create_user(env: Any, suffix: int, now: str) -> str:
    return await D1UserRepository(env.DB).create(
        first_name="Cleanup",
        last_name=f"User {suffix}",
        username=f"cleanup-user-{suffix}",
        email=f"cleanup-{suffix}@example.com",
        phone="+14155552671",
        password_hash="test-hash",
        date_of_birth=None,
        now=now,
    )


async def test_daily_cleanup_removes_only_stale_records(env: Any) -> None:
    """Cleanup is bounded and preserves valid sessions and pending invites."""
    now_dt = datetime(2026, 12, 19, 3, 0, tzinfo=UTC)
    now = _timestamp(now_dt)
    stale_8d = _timestamp(now_dt - timedelta(days=8))
    stale_6d = _timestamp(now_dt - timedelta(days=6))
    stale_31d = _timestamp(now_dt - timedelta(days=31))
    recent_window = _timestamp(now_dt - timedelta(minutes=1))
    future = _timestamp(now_dt + timedelta(days=3))

    user_ids = [await _create_user(env, suffix, now) for suffix in range(1, 5)]
    db = env.DB.connection

    stale_session_id = "stale-session"
    db.execute(
        "INSERT INTO sessions "
        "(id, user_id, token_hash, family_id, expires_at, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            stale_session_id,
            user_ids[0],
            "stale-session-hash",
            "family-stale",
            stale_8d,
            now,
        ),
    )
    db.execute(
        "INSERT INTO sessions "
        "(id, user_id, token_hash, family_id, expires_at, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            "recently-expired-session",
            user_ids[0],
            "recent-session-hash",
            "family-recent",
            stale_6d,
            now,
        ),
    )
    db.execute(
        "INSERT INTO sessions "
        "(id, user_id, token_hash, family_id, expires_at, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            "active-session",
            user_ids[0],
            "active-session-hash",
            "family-active",
            future,
            now,
        ),
    )

    db.execute(
        "INSERT INTO email_verification_tokens "
        "(id, user_id, token_hash, expires_at, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        ("expired-verification", user_ids[0], "expired-v", stale_8d, now),
    )
    db.execute(
        "INSERT INTO email_verification_tokens "
        "(id, user_id, token_hash, expires_at, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        ("recent-verification", user_ids[0], "recent-v", stale_6d, now),
    )

    db.execute(
        "INSERT INTO email_change_requests "
        "(id, user_id, new_email, token_hash, expires_at, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            "expired-email-change",
            user_ids[0],
            "new@example.com",
            "expired-email-change-hash",
            stale_8d,
            now,
        ),
    )

    db.execute(
        "INSERT INTO invitations "
        "(id, user_id, token_hash, expires_at, used_at, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            "old-accepted-invitation",
            user_ids[1],
            "old-invitation-hash",
            _timestamp(now_dt - timedelta(days=40)),
            stale_31d,
            now,
        ),
    )
    db.execute(
        "INSERT INTO invitations "
        "(id, user_id, token_hash, expires_at, used_at, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            "recent-accepted-invitation",
            user_ids[2],
            "recent-invitation-hash",
            stale_8d,
            _timestamp(now_dt - timedelta(days=20)),
            now,
        ),
    )
    db.execute(
        "INSERT INTO invitations "
        "(id, user_id, token_hash, expires_at, used_at, created_at) "
        "VALUES (?, ?, ?, ?, NULL, ?)",
        (
            "resendable-invitation",
            user_ids[3],
            "resendable-invitation-hash",
            _timestamp(now_dt - timedelta(days=40)),
            now,
        ),
    )

    db.execute(
        "INSERT INTO rate_limit_counters "
        "(key, window_start, count, updated_at) "
        "VALUES (?, ?, ?, ?)",
        (
            "stale-counter",
            _timestamp(now_dt - timedelta(days=2)),
            10,
            stale_8d,
        ),
    )
    db.execute(
        "INSERT INTO rate_limit_counters "
        "(key, window_start, count, updated_at) "
        "VALUES (?, ?, ?, ?)",
        ("current-counter", recent_window, 1, now),
    )

    db.execute(
        "INSERT INTO webhook_deliveries "
        "(id, event_id, event_type, url, payload, status, attempts, "
        "next_attempt_at, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, 'dead', 8, ?, ?, ?)",
        (
            "old-dead-webhook",
            "old-dead-event",
            "user.created",
            "https://example.com/hook",
            "{}",
            stale_8d,
            stale_8d,
            _timestamp(now_dt - timedelta(days=91)),
        ),
    )
    db.execute(
        "INSERT INTO webhook_deliveries "
        "(id, event_id, event_type, url, payload, status, attempts, "
        "next_attempt_at, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, 'dead', 8, ?, ?, ?)",
        (
            "recent-dead-webhook",
            "recent-dead-event",
            "user.created",
            "https://example.com/hook",
            "{}",
            stale_8d,
            stale_8d,
            _timestamp(now_dt - timedelta(days=30)),
        ),
    )
    db.execute(
        "INSERT INTO webhook_deliveries "
        "(id, event_id, event_type, url, payload, status, attempts, "
        "next_attempt_at, delivered_at, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, 'delivered', 1, ?, ?, ?, ?)",
        (
            "old-delivered-webhook",
            "old-delivered-event",
            "user.created",
            "https://example.com/hook",
            "{}",
            stale_8d,
            _timestamp(now_dt - timedelta(days=15)),
            stale_8d,
            stale_8d,
        ),
    )
    db.execute(
        "INSERT INTO webhook_deliveries "
        "(id, event_id, event_type, url, payload, status, attempts, "
        "next_attempt_at, delivered_at, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, 'delivered', 1, ?, ?, ?, ?)",
        (
            "recent-delivered-webhook",
            "recent-delivered-event",
            "user.created",
            "https://example.com/hook",
            "{}",
            stale_8d,
            _timestamp(now_dt - timedelta(days=10)),
            stale_8d,
            stale_8d,
        ),
    )

    service = DatabaseMaintenanceService(D1MaintenanceRepository(env.DB), env)
    counts = await service.cleanup(now_dt=now_dt)

    assert counts == {
        "sessions": 1,
        "verification_tokens": 1,
        "email_change_requests": 1,
        "accepted_invitations": 1,
        "rate_limit_counters": 1,
        "delivered_webhooks": 1,
        "dead_webhooks": 1,
    }
    assert (
        db.execute(
            "SELECT id FROM sessions WHERE id = ?", (stale_session_id,)
        ).fetchone()
        is None
    )
    assert (
        db.execute(
            "SELECT id FROM sessions WHERE id = 'active-session'"
        ).fetchone()
        is not None
    )
    assert (
        db.execute(
            "SELECT id FROM sessions WHERE id = 'recently-expired-session'"
        ).fetchone()
        is not None
    )
    assert (
        db.execute(
            "SELECT id FROM invitations WHERE id = 'resendable-invitation'"
        ).fetchone()
        is not None
    )
    assert (
        db.execute(
            "SELECT id FROM invitations WHERE id = 'recent-accepted-invitation'"
        ).fetchone()
        is not None
    )
    assert (
        db.execute(
            "SELECT id FROM webhook_deliveries WHERE id = 'recent-dead-webhook'"
        ).fetchone()
        is not None
    )
    assert (
        db.execute(
            "SELECT id FROM webhook_deliveries "
            "WHERE id = 'recent-delivered-webhook'"
        ).fetchone()
        is not None
    )

    second_pass = await service.cleanup(now_dt=now_dt)
    assert not any(second_pass.values())
