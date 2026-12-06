"""User repository contract."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping


class UserRepository(Protocol):
    """Persistence boundary for user records."""

    async def find_by_email(self, email: str) -> Mapping[str, Any] | None:
        """Fetch a user by email, including authentication fields."""
        ...

    async def get_public(self, user_id: str) -> Mapping[str, Any] | None:
        """Fetch a user's public profile."""
        ...

    async def create(
        self,
        *,
        first_name: str,
        last_name: str,
        email: str,
        phone: str,
        password_hash: str,
        date_of_birth: str | None,
        now: str,
    ) -> str:
        """Insert a user and return its identifier."""
        ...

    async def update_profile(
        self,
        user_id: str,
        updates: Mapping[str, str | None],
        *,
        now: str,
    ) -> Mapping[str, Any] | None:
        """Update mutable profile fields and return the public profile."""
        ...

    async def record_login(self, user_id: str, now: str) -> None:
        """Record a successful login timestamp."""
        ...

    async def delete(self, user_id: str) -> None:
        """Delete a user and cascading authentication records."""
        ...
