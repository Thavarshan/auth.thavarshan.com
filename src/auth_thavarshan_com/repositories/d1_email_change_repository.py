"""D1 persistence adapter for pending email-address changes."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from auth_thavarshan_com.db.d1 import (
    execute,
    execute_batch,
    fetch_one,
    result_changes,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from auth_thavarshan_com.contracts.protocols.database import Database


class D1EmailChangeRepository:
    """Persist email-change requests using Cloudflare D1."""

    def __init__(self, db: Database) -> None:
        """Store the D1 binding used by this repository."""
        self._db = db

    async def create(
        self,
        *,
        user_id: str,
        new_email: str,
        token_hash: str,
        expires_at: str,
        now: str,
    ) -> None:
        """Insert a request, replacing any earlier pending request for user."""
        await execute(
            self._db,
            "INSERT INTO email_change_requests "
            "(id, user_id, new_email, token_hash, expires_at, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET "
            "new_email = excluded.new_email, "
            "token_hash = excluded.token_hash, "
            "expires_at = excluded.expires_at, used_at = NULL, "
            "created_at = excluded.created_at",
            (
                str(uuid.uuid4()),
                user_id,
                new_email,
                token_hash,
                expires_at,
                now,
            ),
        )

    async def find_by_token_hash(
        self, token_hash: str
    ) -> Mapping[str, Any] | None:
        """Look up token state without returning its persisted digest."""
        return await fetch_one(
            self._db,
            "SELECT id, user_id, new_email, expires_at, used_at "
            "FROM email_change_requests WHERE token_hash = ?",
            (token_hash,),
        )

    async def confirm(
        self, *, token_id: str, user_id: str, token_hash: str, now: str
    ) -> str:
        """Atomically apply the address change and consume its token."""
        update_user = self._db.prepare(
            "UPDATE users SET "
            "email = (SELECT new_email FROM email_change_requests "
            "WHERE id = ?), "
            "email_verified_at = ?, updated_at = ? "
            "WHERE id = ? "
            "AND EXISTS (SELECT 1 FROM email_change_requests "
            "WHERE id = ? AND user_id = ? AND used_at IS NULL "
            "AND token_hash = ? AND expires_at > ?) "
            "AND NOT EXISTS (SELECT 1 FROM users AS existing "
            "WHERE existing.email = (SELECT new_email "
            "FROM email_change_requests WHERE id = ?) "
            "AND existing.id != ?)"
        ).bind(
            token_id,
            now,
            now,
            user_id,
            token_id,
            user_id,
            token_hash,
            now,
            token_id,
            user_id,
        )
        consume_token = self._db.prepare(
            "UPDATE email_change_requests SET used_at = ? "
            "WHERE id = ? AND user_id = ? AND used_at IS NULL "
            "AND token_hash = ? AND expires_at > ?"
        ).bind(now, token_id, user_id, token_hash, now)
        results = await execute_batch(self._db, [update_user, consume_token])
        if result_changes(results[1]) != 1:
            return "invalid"
        if result_changes(results[0]) == 1:
            return "confirmed"
        return "email_in_use"
