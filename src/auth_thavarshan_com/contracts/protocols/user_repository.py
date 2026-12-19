"""Persistence contract for user records.

Repositories return plain mappings so services do not depend on an ORM or on
the concrete D1 adapter. Public-profile reads intentionally omit password and
verification internals.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping


class UserRepository(Protocol):
    """Persistence boundary for user records."""

    async def find_by_email(self, email: str) -> Mapping[str, Any] | None:
        """Fetch a user by email, including authentication fields."""
        ...

    async def get_auth_by_id(self, user_id: str) -> Mapping[str, Any] | None:
        """Fetch authentication fields for an identified account."""
        ...

    async def find_by_username(self, username: str) -> Mapping[str, Any] | None:
        """Fetch a user by username, returning at least its identifier."""
        ...

    async def get_public(self, user_id: str) -> Mapping[str, Any] | None:
        """Fetch a user's public profile."""
        ...

    async def list_public(
        self,
        *,
        limit: int,
        after_id: str | None = None,
        email: str | None = None,
    ) -> list[Mapping[str, Any]]:
        """List public profiles in stable ID order, optionally by email."""
        ...

    async def create(
        self,
        *,
        first_name: str,
        last_name: str,
        username: str,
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
        """Update mutable profile fields and return the public profile.

        The adapter must reject unknown field names rather than interpolating
        arbitrary keys into SQL.
        """
        ...

    async def update_admin_user(
        self,
        user_id: str,
        updates: Mapping[str, str | bool | None],
        *,
        now: str,
    ) -> Mapping[str, Any] | None:
        """Update an allowlisted admin-managed profile and return it."""
        ...

    async def update_roles(
        self, user_id: str, roles: list[str], *, now: str
    ) -> Mapping[str, Any] | None:
        """Replace roles and invalidate the user's existing access tokens."""
        ...

    async def bump_token_version(self, user_id: str, now: str) -> int:
        """Increment user access-token version; return the new version."""
        ...

    async def update_password_hash(
        self, user_id: str, password_hash: str, *, now: str
    ) -> None:
        """Replace the stored password hash for a user."""
        ...

    async def record_login(self, user_id: str, now: str) -> None:
        """Record a successful login timestamp."""
        ...

    async def delete(self, user_id: str) -> None:
        """Delete a user and cascading authentication records."""
        ...
