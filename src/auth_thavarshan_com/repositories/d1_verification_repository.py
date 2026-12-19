"""D1 persistence adapter for one-time email verification tokens.

Only token hashes are persisted, and conditional updates ensure consumption
cannot succeed for an expired or previously used token.
"""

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
    """Implement verification-token persistence using Cloudflare D1."""

    def __init__(self, db: Database) -> None:
        """Store the D1 binding used by this repository."""
        self._db = db

    async def create(
        self,
        *,
        user_id: str,
        token_hash: str,
        expires_at: str,
        now: str,
    ) -> None:
        """Insert the hashed token and its validity window."""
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
        """Fetch token state without returning its stored hash."""
        return await fetch_one(
            self._db,
            "SELECT id, user_id, expires_at, used_at "
            "FROM email_verification_tokens WHERE token_hash = ?",
            (token_hash,),
        )

    async def consume(self, *, token_id: str, user_id: str, now: str) -> bool:
        """Consume an unexpired token and mark its user verified.

        All conditional updates are submitted in one D1 batch; the result
        reports whether the token's single-use transition succeeded.
        """
        statements = [
            self._db.prepare(
                "UPDATE email_verification_tokens SET used_at = ? "
                "WHERE id = ? AND used_at IS NULL AND expires_at > ?"
            ).bind(now, token_id, now),
            self._db.prepare(
                "UPDATE users SET email_verified_at = ?, updated_at = ? "
                "WHERE id = ? AND email_verified_at IS NULL AND EXISTS ("
                "SELECT 1 FROM email_verification_tokens "
                "WHERE id = ? AND user_id = ? AND used_at = ? "
                "AND expires_at > ?)"
            ).bind(now, now, user_id, token_id, user_id, now, now),
            self._db.prepare(
                "UPDATE email_verification_tokens SET used_at = ? "
                "WHERE user_id = ? AND used_at IS NULL AND EXISTS ("
                "SELECT 1 FROM email_verification_tokens "
                "WHERE id = ? AND user_id = ? AND used_at = ? "
                "AND expires_at > ?)"
            ).bind(now, user_id, token_id, user_id, now, now),
        ]
        results = await execute_batch(self._db, statements)

        return result_changes(results[0]) == 1
