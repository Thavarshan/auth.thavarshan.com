"""Shared account insertion rules used by registration and invitations."""

from __future__ import annotations

from typing import TYPE_CHECKING

from auth_thavarshan_com.contracts.errors.duplicate_email_error import (
    DuplicateEmailError,
)
from auth_thavarshan_com.contracts.errors.duplicate_username_error import (
    DuplicateUsernameError,
)
from auth_thavarshan_com.core.validation import (
    RESERVED_USERNAMES,
    is_unique_violation,
    username_base,
    username_candidate,
)

if TYPE_CHECKING:
    from auth_thavarshan_com.contracts.protocols.user_repository import (
        UserRepository,
    )


async def create_user_with_generated_username(
    users: UserRepository,
    *,
    first_name: str,
    last_name: str,
    email: str,
    phone: str,
    password_hash: str,
    date_of_birth: str | None,
    now: str,
) -> str:
    """Insert a user with a unique generated handle, retrying name races."""
    base = username_base(first_name, last_name)
    candidate = base
    suffix = 2
    while candidate in RESERVED_USERNAMES or (
        await users.find_by_username(candidate) is not None
    ):
        candidate = username_candidate(base, suffix)
        suffix += 1

    for _attempt in range(100):
        try:
            return await users.create(
                first_name=first_name,
                last_name=last_name,
                username=candidate,
                email=email,
                phone=phone,
                password_hash=password_hash,
                date_of_birth=date_of_birth,
                now=now,
            )
        except Exception as exc:
            if not is_unique_violation(exc):
                raise
            if await users.find_by_email(email) is not None:
                raise DuplicateEmailError from exc
            candidate = username_candidate(base, suffix)
            suffix += 1

    raise DuplicateUsernameError
