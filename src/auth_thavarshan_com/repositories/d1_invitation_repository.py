"""D1 persistence adapter for invitations and password setup tokens."""

from __future__ import annotations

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


class D1InvitationRepository:
    """Implement invitation persistence using Cloudflare D1."""

    def __init__(self, db: Database) -> None:
        """Store the D1 binding used by this repository."""
        self._db = db

    async def create(
        self,
        *,
        invitation_id: str,
        user_id: str,
        token_hash: str,
        expires_at: str,
        now: str,
    ) -> None:
        """Insert one invitation with only the token digest."""
        await execute(
            self._db,
            "INSERT INTO invitations "
            "(id, user_id, token_hash, expires_at, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (invitation_id, user_id, token_hash, expires_at, now),
        )

    async def find_by_id(self, invitation_id: str) -> Mapping[str, Any] | None:
        """Fetch invitation state and its user's normalized email."""
        return await fetch_one(
            self._db,
            "SELECT invitations.id, invitations.user_id, invitations.used_at, "
            "users.email FROM invitations "
            "JOIN users ON users.id = invitations.user_id "
            "WHERE invitations.id = ?",
            (invitation_id,),
        )

    async def replace_token(
        self,
        *,
        invitation_id: str,
        token_hash: str,
        expires_at: str,
        now: str,
    ) -> bool:
        """Replace an unused token; a completed invite cannot be resent."""
        result = await execute(
            self._db,
            "UPDATE invitations SET token_hash = ?, expires_at = ?, "
            "created_at = ? WHERE id = ? AND used_at IS NULL",
            (token_hash, expires_at, now, invitation_id),
        )
        return result_changes(result) == 1

    async def set_password(
        self, *, token_hash: str, password_hash: str, now: str
    ) -> str | None:
        """Set the password and consume the token in one D1 transaction."""
        statements = [
            self._db.prepare(
                "UPDATE users SET password_hash = ?, email_verified_at = ?, "
                "updated_at = ? WHERE is_active = 1 "
                "AND email_verified_at IS NULL "
                "AND id = (SELECT user_id FROM invitations "
                "WHERE token_hash = ? AND used_at IS NULL AND expires_at > ?)"
            ).bind(password_hash, now, now, token_hash, now),
            self._db.prepare(
                "UPDATE invitations SET used_at = ? "
                "WHERE token_hash = ? AND used_at IS NULL AND expires_at > ? "
                "AND EXISTS (SELECT 1 FROM users "
                "WHERE users.id = invitations.user_id AND users.is_active = 1 "
                "AND users.email_verified_at = ? AND users.password_hash = ?)"
            ).bind(now, token_hash, now, now, password_hash),
        ]
        results = await execute_batch(self._db, statements)
        if result_changes(results[0]) != 1 or result_changes(results[1]) != 1:
            return None

        row = await fetch_one(
            self._db,
            "SELECT user_id FROM invitations WHERE token_hash = ? "
            "AND used_at = ?",
            (token_hash, now),
        )
        return str(row["user_id"]) if row is not None else None
