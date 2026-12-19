"""Persistence contract for pending email-address changes."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping


class EmailChangeRepository(Protocol):
    """Persistence boundary for email-change tokens and confirmation."""

    async def create(
        self,
        *,
        user_id: str,
        new_email: str,
        token_hash: str,
        expires_at: str,
        now: str,
    ) -> None:
        """Create or replace the user's pending change and token."""
        ...

    async def find_by_token_hash(
        self, token_hash: str
    ) -> Mapping[str, Any] | None:
        """Find a pending change by the digest of its raw token."""
        ...

    async def confirm(
        self, *, token_id: str, user_id: str, token_hash: str, now: str
    ) -> str:
        """Consume a valid token and conditionally update the user's email.

        Returns ``confirmed``, ``email_in_use``, or ``invalid``. The token is
        consumed for both successful confirmation and a uniqueness conflict.
        """
        ...
