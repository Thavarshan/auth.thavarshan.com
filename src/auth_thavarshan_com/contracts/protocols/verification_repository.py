"""Persistence contract for email verification tokens.

Tokens are single-use. The adapter consumes a token and marks the associated
user as verified in one atomic batch so a retry cannot verify twice.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping


class VerificationRepository(Protocol):
    """Persistence boundary for email verification tokens."""

    async def create(
        self,
        *,
        user_id: str,
        token_hash: str,
        expires_at: str,
        now: str,
    ) -> None:
        """Insert a verification token."""
        ...

    async def find_by_token_hash(
        self, token_hash: str
    ) -> Mapping[str, Any] | None:
        """Fetch a verification token by hash."""
        ...

    async def consume(self, *, token_id: str, user_id: str, now: str) -> bool:
        """Atomically consume a token and verify its user.

        Returns:
            ``True`` when the token was still unused and unexpired, otherwise
            ``False``.
        """
        ...
