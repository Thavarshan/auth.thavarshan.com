"""D1-backed session repository."""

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


class D1SessionRepository:
    """Persist refresh sessions in Cloudflare D1."""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def create(
        self,
        *,
        user_id: str,
        family_id: str | None,
        token_hash: str,
        expires_at: str,
        now: str,
    ) -> None:
        """Insert a session."""
        session_id = str(uuid.uuid4())
        family = family_id or str(uuid.uuid4())
        await execute(
            self._db,
            "INSERT INTO sessions "
            "(id, user_id, token_hash, family_id, expires_at, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (session_id, user_id, token_hash, family, expires_at, now),
        )

    async def find_by_token_hash(
        self, token_hash: str
    ) -> Mapping[str, Any] | None:
        """Fetch a session and its user's active flag by token hash."""
        return await fetch_one(
            self._db,
            "SELECT s.id, s.user_id, s.family_id, s.expires_at, s.revoked_at, "
            "u.is_active FROM sessions s "
            "JOIN users u ON u.id = s.user_id WHERE s.token_hash = ?",
            (token_hash,),
        )

    async def revoke_family(self, family_id: str, now: str) -> None:
        """Revoke every active session in a family."""
        await execute(
            self._db,
            "UPDATE sessions SET revoked_at = ? "
            "WHERE family_id = ? AND revoked_at IS NULL",
            (now, family_id),
        )

    async def rotate(
        self,
        *,
        old_session_id: str,
        user_id: str,
        family_id: str,
        token_hash: str,
        expires_at: str,
        now: str,
    ) -> bool:
        """Atomically replace an active session."""
        new_id = str(uuid.uuid4())
        statements = [
            self._db.prepare(
                "INSERT INTO sessions "
                "(id, user_id, token_hash, family_id, expires_at, created_at) "
                "SELECT ?, ?, ?, ?, ?, ? WHERE EXISTS ("
                "SELECT 1 FROM sessions "
                "WHERE id = ? AND revoked_at IS NULL AND expires_at > ?)"
            ).bind(
                new_id,
                user_id,
                token_hash,
                family_id,
                expires_at,
                now,
                old_session_id,
                now,
            ),
            self._db.prepare(
                "UPDATE sessions SET revoked_at = ?, "
                "replaced_by_session_id = ? "
                "WHERE id = ? AND revoked_at IS NULL"
            ).bind(now, new_id, old_session_id),
        ]
        results = await execute_batch(self._db, statements)
        return result_changes(results[0]) == 1

    async def revoke(self, token_hash: str, now: str) -> None:
        """Revoke the session identified by a token hash."""
        await execute(
            self._db,
            "UPDATE sessions SET revoked_at = ? "
            "WHERE token_hash = ? AND revoked_at IS NULL",
            (now, token_hash),
        )

    async def revoke_all(self, user_id: str, now: str) -> None:
        """Revoke every active session for a user."""
        await execute(
            self._db,
            "UPDATE sessions SET revoked_at = ? "
            "WHERE user_id = ? AND revoked_at IS NULL",
            (now, user_id),
        )
