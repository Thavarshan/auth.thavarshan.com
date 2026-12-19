"""Persistence contract for one-time invitation and password setup records."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping


class InvitationRepository(Protocol):
    """Persistence boundary for invitation records."""

    async def create(
        self,
        *,
        invitation_id: str,
        user_id: str,
        token_hash: str,
        expires_at: str,
        now: str,
    ) -> None:
        """Insert a pending invitation and its token hash."""
        ...

    async def find_by_id(self, invitation_id: str) -> Mapping[str, Any] | None:
        """Fetch an invitation and the invited user's email address."""
        ...

    async def replace_token(
        self,
        *,
        invitation_id: str,
        token_hash: str,
        expires_at: str,
        now: str,
    ) -> bool:
        """Replace a pending token, invalidating the previous link."""
        ...

    async def set_password(
        self, *, token_hash: str, password_hash: str, now: str
    ) -> str | None:
        """Consume a valid token, set the password, and verify the email."""
        ...
