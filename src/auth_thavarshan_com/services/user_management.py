"""Administrator operations for browsing and managing user accounts."""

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
from auth_thavarshan_com.core.validation import (
    is_unique_violation,
    normalize_role,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from auth_thavarshan_com.contracts.protocols.user_repository import (
        UserRepository,
    )
    from auth_thavarshan_com.services.webhooks import WebhookService


class UserManagementService:
    """List, retrieve, update, and delete users for administrators."""

    def __init__(
        self,
        users: UserRepository,
        webhooks: WebhookService | None = None,
    ) -> None:
        """Connect user storage with optional lifecycle webhooks."""
        self._users = users
        self._webhooks = webhooks

    async def list_users(
        self,
        *,
        limit: int,
        cursor: str | None = None,
        email: str | None = None,
    ) -> dict[str, Any]:
        """Return an ID-ordered page and its next cursor, if any."""
        rows = await self._users.list_public(
            limit=limit + 1,
            after_id=cursor,
            email=email,
        )
        has_more = len(rows) > limit
        items = [dict(row) for row in rows[:limit]]
        return {
            "items": items,
            "limit": limit,
            "next_cursor": str(items[-1]["id"]) if has_more and items else None,
        }

    async def get_user(self, user_id: str) -> dict[str, Any]:
        """Return a user's public profile regardless of activation state."""
        user = await self._users.get_public(user_id)
        if user is None:
            raise UserNotFoundError
        return dict(user)

    async def update_user(
        self,
        user_id: str,
        updates: Mapping[str, str | bool | None],
    ) -> dict[str, Any]:
        """Apply admin changes while protecting permanent administrators."""
        current = await self.get_user(user_id)
        was_admin = bool(int(current["is_admin"]))
        will_be_admin = bool(updates.get("is_admin", was_admin))
        if (was_admin and updates.get("is_admin") is False) or (
            will_be_admin and updates.get("is_active") is False
        ):
            raise AdminProtectedError

        if "username" in updates and updates["username"] != current.get(
            "username"
        ):
            existing = await self._users.find_by_username(
                str(updates["username"])
            )
            if existing is not None and existing["id"] != user_id:
                raise DuplicateUsernameError

        try:
            user = await self._users.update_admin_user(
                user_id, updates, now=now_iso()
            )
        except Exception as exc:
            if is_unique_violation(exc):
                raise DuplicateUsernameError from exc
            if "Cannot deactivate or demote" in str(exc):
                raise AdminProtectedError from exc
            raise
        if user is None:
            raise UserNotFoundError

        updated = dict(user)
        deactivated = bool(int(current["is_active"])) and not bool(
            int(updated["is_active"])
        )
        if self._webhooks is not None:
            event = "user.deactivated" if deactivated else "user.updated"
            await self._webhooks.emit(
                event,
                {**updated, "changed_fields": sorted(updates)},
            )
        return updated

    async def assign_roles(
        self, user_id: str, roles: list[str]
    ) -> dict[str, Any]:
        """Replace an active user's roles and invalidate prior access tokens."""
        normalized = [normalize_role(role) for role in roles]
        if len(set(normalized)) != len(normalized):
            raise ValueError("Role names must be unique")
        normalized.sort()

        user = await self.get_user(user_id)
        if not int(user["is_active"]):
            raise InactiveAccountError
        if user.get("roles", []) == normalized:
            return user

        updated = await self._users.update_roles(
            user_id, normalized, now=now_iso()
        )
        if updated is None:
            raise UserNotFoundError
        result = dict(updated)
        if self._webhooks is not None:
            await self._webhooks.emit(
                "user.updated",
                {**result, "changed_fields": ["roles"]},
            )
        return result

    async def delete_user(self, user_id: str) -> None:
        """Delete any user except a protected permanent administrator."""
        user = await self.get_user(user_id)
        if int(user["is_admin"]):
            raise AdminProtectedError
        try:
            await self._users.delete(user_id)
        except Exception as exc:
            if "Cannot delete" in str(exc):
                raise AdminProtectedError from exc
            raise
        if self._webhooks is not None:
            await self._webhooks.emit("user.deleted", user)
