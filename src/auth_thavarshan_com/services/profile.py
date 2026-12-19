"""Business rules for reading, updating, and deleting user profiles.

Profile responses are obtained through the public repository projection, and
mutations are restricted to active non-admin accounts where applicable.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from auth_thavarshan_com.contracts.errors.admin_protected_error import (
    AdminProtectedError,
)
from auth_thavarshan_com.contracts.errors.duplicate_username_error import (
    DuplicateUsernameError,
)
from auth_thavarshan_com.contracts.errors.inactive_account_error import (
    InactiveAccountError,
)
from auth_thavarshan_com.contracts.errors.user_not_found_error import (
    UserNotFoundError,
)
from auth_thavarshan_com.core.time import now_iso
from auth_thavarshan_com.core.validation import is_unique_violation

if TYPE_CHECKING:
    from collections.abc import Mapping

    from auth_thavarshan_com.contracts.protocols.user_repository import (
        UserRepository,
    )


class ProfileService:
    """Read, update, and delete authenticated user profiles.

    Password, role, activation, and verification state are intentionally
    outside the mutable profile surface.
    """

    def __init__(self, users: UserRepository) -> None:
        self._users = users

    async def get_current_user(self, user_id: str) -> dict[str, Any]:
        """Return a public profile or raise when the account is unavailable."""
        user = await self._users.get_public(user_id)
        if user is None:
            raise UserNotFoundError
        if not int(user["is_active"]):
            raise InactiveAccountError
        return dict(user)

    async def update_current_user(
        self,
        user_id: str,
        updates: Mapping[str, str | None],
    ) -> dict[str, Any]:
        """Update an active user's allowed fields and return the new profile.

        A username change must not take a handle owned by another account;
        keeping the current username is allowed. The database unique
        constraint closes the race between the check and the update.
        """
        current = await self.get_current_user(user_id)
        if "username" in updates and updates["username"] != current.get(
            "username"
        ):
            existing = await self._users.find_by_username(
                str(updates["username"])
            )
            if existing is not None and existing["id"] != user_id:
                raise DuplicateUsernameError
        try:
            user = await self._users.update_profile(
                user_id, updates, now=now_iso()
            )
        except Exception as exc:
            if is_unique_violation(exc):
                raise DuplicateUsernameError from exc
            raise
        if user is None:
            raise UserNotFoundError
        return dict(user)

    async def delete_current_user(self, user_id: str) -> None:
        """Delete an active user unless admin protections apply."""
        user = await self.get_current_user(user_id)
        if int(user["is_admin"]):
            raise AdminProtectedError
        try:
            await self._users.delete(user_id)
        except Exception as exc:
            if "Cannot delete" in str(exc):
                raise AdminProtectedError from exc
            raise
