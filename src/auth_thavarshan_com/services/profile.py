"""Self-service profile flows."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from auth_thavarshan_com.contracts.errors.admin_protected_error import (
    AdminProtectedError,
)
from auth_thavarshan_com.contracts.errors.inactive_account_error import (
    InactiveAccountError,
)
from auth_thavarshan_com.contracts.errors.user_not_found_error import (
    UserNotFoundError,
)
from auth_thavarshan_com.core.time import now_iso

if TYPE_CHECKING:
    from collections.abc import Mapping

    from auth_thavarshan_com.contracts.protocols.user_repository import (
        UserRepository,
    )


class ProfileService:
    """Read, update, and delete authenticated user profiles."""

    def __init__(self, users: UserRepository) -> None:
        self._users = users

    async def get_current_user(self, user_id: str) -> dict[str, Any]:
        """Load an active user profile."""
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
        """Update an active user's mutable profile fields."""
        await self.get_current_user(user_id)
        user = await self._users.update_profile(user_id, updates, now=now_iso())
        if user is None:
            raise UserNotFoundError
        return dict(user)

    async def delete_current_user(self, user_id: str) -> None:
        """Delete an active user's account unless it is a permanent admin."""
        user = await self.get_current_user(user_id)
        if int(user["is_admin"]):
            raise AdminProtectedError
        try:
            await self._users.delete(user_id)
        except Exception as exc:
            if "Cannot delete" in str(exc):
                raise AdminProtectedError from exc
            raise
