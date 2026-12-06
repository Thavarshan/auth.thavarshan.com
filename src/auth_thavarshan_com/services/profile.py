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


async def get_current_user(
    users: UserRepository, user_id: str
) -> dict[str, Any]:
    """Load an active user profile."""
    user = await users.get_public(user_id)
    if user is None:
        raise UserNotFoundError
    if not int(user["is_active"]):
        raise InactiveAccountError
    return dict(user)


async def update_current_user(
    users: UserRepository,
    user_id: str,
    updates: Mapping[str, str | None],
) -> dict[str, Any]:
    """Update an active user's mutable profile fields."""
    await get_current_user(users, user_id)
    user = await users.update_profile(user_id, updates, now=now_iso())
    if user is None:
        raise UserNotFoundError
    return dict(user)


async def delete_current_user(users: UserRepository, user_id: str) -> None:
    """Delete an active user's account unless it is a permanent admin."""
    user = await get_current_user(users, user_id)
    if int(user["is_admin"]):
        raise AdminProtectedError
    try:
        await users.delete(user_id)
    except Exception as exc:
        if "Cannot delete" in str(exc):
            raise AdminProtectedError from exc
        raise
