"""D1-backed email verification repository."""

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


class D1VerificationRepository:
    """Persist email verification tokens in Cloudflare D1."""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def create(
        self,
        *,
        user_id: str,
        token_hash: str,
        expires_at: str,
        now: str,
    ) -> None:
        """Insert a verification token."""
        await execute(
            self._db,
            "INSERT INTO email_verification_tokens "
            "(id, user_id, token_hash, expires_at, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (str(uuid.uuid4()), user_id, token_hash, expires_at, now),
        )

    async def find_by_token_hash(
        self, token_hash: str
    ) -> Mapping[str, Any] | None:
        """Fetch a verification token by hash."""
        return await fetch_one(
            self._db,
            "SELECT id, user_id, expires_at, used_at "
            "FROM email_verification_tokens WHERE token_hash = ?",
            (token_hash,),
        )

    async def consume(self, *, token_id: str, user_id: str, now: str) -> bool:
        """Atomically consume a token and verify its user."""
        statements = [
            self._db.prepare(
                "UPDATE email_verification_tokens SET used_at = ? "
                "WHERE id = ? AND used_at IS NULL AND expires_at > ?"
            ).bind(now, token_id, now),
            self._db.prepare(
                "UPDATE users SET email_verified_at = ?, updated_at = ? "
                "WHERE id = ? AND email_verified_at IS NULL"
            ).bind(now, now, user_id),
            self._db.prepare(
                "UPDATE email_verification_tokens SET used_at = ? "
                "WHERE user_id = ? AND used_at IS NULL"
            ).bind(now, user_id),
        ]
        results = await execute_batch(self._db, statements)
        return result_changes(results[0]) == 1
