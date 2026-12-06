"""Persistence contract for refresh sessions.

A session family groups every token produced by repeated refreshes. Storing the
family lets the service revoke all descendants when a rotated token is reused.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping


class SessionRepository(Protocol):
    """Persistence boundary for refresh sessions."""

    async def create(
        self,
        *,
        user_id: str,
        family_id: str | None,
        token_hash: str,
        expires_at: str,
        now: str,
    ) -> None:
        """Insert a session.

        When ``family_id`` is ``None``, the adapter starts a new session family.
        """
        ...

    async def find_by_token_hash(
        self, token_hash: str
    ) -> Mapping[str, Any] | None:
        """Fetch a session and its user's active flag by token hash."""
        ...

    async def revoke_family(self, family_id: str, now: str) -> None:
        """Revoke every active session in a family."""
        ...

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
        """Atomically replace an active session.

        Returns:
            ``True`` when the old session was still active and the replacement
            was inserted, otherwise ``False``.
        """
        ...

    async def revoke(self, token_hash: str, now: str) -> None:
        """Revoke the session identified by a token hash."""
        ...

    async def revoke_all(self, user_id: str, now: str) -> None:
        """Revoke every active session for a user."""
        ...
