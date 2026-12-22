"""Authenticated password changes and credential-change notifications."""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING

from auth_thavarshan_com.contracts.errors import (
    EmailDeliveryError,
    InactiveAccountError,
    InvalidCredentialsError,
    UserNotFoundError,
)
from auth_thavarshan_com.core.passwords import (
    validate_password_strength,
)
from auth_thavarshan_com.core.time import now_iso

if TYPE_CHECKING:
    from auth_thavarshan_com.contracts.protocols.email_sender import EmailSender
    from auth_thavarshan_com.contracts.protocols.password_hasher import (
        PasswordHasher,
    )
    from auth_thavarshan_com.contracts.protocols.user_repository import (
        UserRepository,
    )
    from auth_thavarshan_com.services.sessions import SessionService


class PasswordChangeService:
    """Change passwords after current-password verification."""

    def __init__(
        self,
        users: UserRepository,
        sessions: SessionService,
        emails: EmailSender,
        password_hasher: PasswordHasher,
    ) -> None:
        """Connect user lookup, session revocation, and email delivery."""
        self._users = users
        self._sessions = sessions
        self._emails = emails
        self._password_hasher = password_hasher

    async def change_password(
        self,
        user_id: str,
        *,
        current_password: str,
        new_password: str,
    ) -> None:
        """Persist a new password and revoke all of the account's tokens."""
        account = await self._users.get_auth_by_id(user_id)
        if account is None:
            raise UserNotFoundError
        if not int(account["is_active"]):
            raise InactiveAccountError
        if not await self._password_hasher.verify_password(
            current_password, str(account["password_hash"])
        ):
            raise InvalidCredentialsError

        validate_password_strength(new_password)
        await self._users.update_password_hash(
            user_id,
            await self._password_hasher.hash_password(new_password),
            now=now_iso(),
        )
        # This revokes refresh sessions and bumps token_version.
        # The access token for this request then becomes invalid.
        await self._sessions.revoke_all_sessions(user_id)
        await self._send_password_changed_notice(str(account["email"]))

    async def _send_password_changed_notice(self, email: str) -> None:
        """Send a best-effort security notice after the password is changed."""
        with contextlib.suppress(EmailDeliveryError):
            await self._emails.send_account_email(
                to_email=email, kind="password_changed"
            )
