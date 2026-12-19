"""Business rules for reading, updating, and deleting user profiles.

Profile responses are obtained through the public repository projection, and
mutations are restricted to active non-admin accounts where applicable.
"""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING, Any

from auth_thavarshan_com.contracts.errors.admin_protected_error import (
    AdminProtectedError,
)
from auth_thavarshan_com.contracts.errors.duplicate_username_error import (
    DuplicateUsernameError,
)
from auth_thavarshan_com.contracts.errors.email_delivery_error import (
    EmailDeliveryError,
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

    from auth_thavarshan_com.contracts.protocols.email_sender import (
        EmailSender,
    )
    from auth_thavarshan_com.contracts.protocols.user_repository import (
        UserRepository,
    )
    from auth_thavarshan_com.services.webhooks import WebhookService


class ProfileService:
    """Read, update, and delete authenticated user profiles.

    Password, role, activation, and verification state are intentionally
    outside the mutable profile surface.
    """

    def __init__(
        self,
        users: UserRepository,
        webhooks: WebhookService | None = None,
        emails: EmailSender | None = None,
    ) -> None:
        self._users = users
        self._webhooks = webhooks
        self._emails = emails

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
        updated = dict(user)
        if self._webhooks is not None:
            await self._webhooks.emit(
                "user.updated",
                {**updated, "changed_fields": sorted(updates)},
            )
        await self._send_notice(
            updated,
            kind="profile_updated",
            changed_fields=tuple(sorted(updates)),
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

        current = await self.get_current_user(user_id)
        if current.get("roles", []) == normalized:
            return current

        user = await self._users.update_roles(
            user_id, normalized, now=now_iso()
        )
        if user is None:
            raise UserNotFoundError
        updated = dict(user)
        if self._webhooks is not None:
            await self._webhooks.emit(
                "user.updated",
                {**updated, "changed_fields": ["roles"]},
            )
        return updated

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
        if self._webhooks is not None:
            await self._webhooks.emit("user.deleted", user)
        await self._send_notice(user, kind="account_deleted")

    async def _send_notice(
        self,
        profile: Mapping[str, Any],
        *,
        kind: str,
        changed_fields: tuple[str, ...] = (),
    ) -> None:
        """Best-effort account email; failures are already logged."""
        if self._emails is None:
            return
        with contextlib.suppress(EmailDeliveryError):
            await self._emails.send_account_email(
                to_email=str(profile["email"]),
                kind=kind,
                changed_fields=changed_fields,
            )
