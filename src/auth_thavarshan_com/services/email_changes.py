"""Request and confirm verified changes to a user's email address."""

from __future__ import annotations

import contextlib
from datetime import timedelta
from typing import TYPE_CHECKING

from auth_thavarshan_com.contracts.errors import (
    DuplicateEmailError,
    EmailDeliveryError,
    EmailUnchangedError,
    InactiveAccountError,
    InvalidCredentialsError,
    InvalidEmailChangeTokenError,
    UserNotFoundError,
)
from auth_thavarshan_com.core.time import to_iso, utc_now
from auth_thavarshan_com.core.validation import normalize_email
from auth_thavarshan_com.security.tokens.opaque import (
    generate_verification_token,
    hash_token,
)

if TYPE_CHECKING:
    from auth_thavarshan_com.contracts.protocols import EmailChangeRepository
    from auth_thavarshan_com.contracts.protocols.email_sender import EmailSender
    from auth_thavarshan_com.contracts.protocols.password_hasher import (
        PasswordHasher,
    )
    from auth_thavarshan_com.contracts.protocols.user_repository import (
        UserRepository,
    )
    from auth_thavarshan_com.services.webhooks import WebhookService

EMAIL_CHANGE_TOKEN_TTL = timedelta(hours=24)


class EmailChangeService:
    """Manage the pending and verified email-address transition."""

    def __init__(
        self,
        users: UserRepository,
        changes: EmailChangeRepository,
        emails: EmailSender,
        password_hasher: PasswordHasher,
        webhooks: WebhookService | None = None,
    ) -> None:
        """Connect the user, request, email, and optional webhook services."""
        self._users = users
        self._changes = changes
        self._emails = emails
        self._password_hasher = password_hasher
        self._webhooks = webhooks

    async def request_change(
        self, user_id: str, *, new_email: str, password: str
    ) -> bool:
        """Require the current password and email a one-time confirmation link.

        The existing email remains the account's active email until the token
        is confirmed. A new request replaces and invalidates any prior request.
        """
        current = await self._users.get_auth_by_id(user_id)
        if current is None:
            raise UserNotFoundError
        if not int(current["is_active"]):
            raise InactiveAccountError
        if not await self._password_hasher.verify_password(
            password, str(current["password_hash"])
        ):
            raise InvalidCredentialsError

        normalized_email = normalize_email(new_email)
        if normalized_email == str(current["email"]):
            raise EmailUnchangedError
        existing = await self._users.find_by_email(normalized_email)
        if existing is not None:
            raise DuplicateEmailError

        now_dt = utc_now()
        now = to_iso(now_dt)
        raw_token = generate_verification_token()
        await self._changes.create(
            user_id=user_id,
            new_email=normalized_email,
            token_hash=hash_token(raw_token),
            expires_at=to_iso(now_dt + EMAIL_CHANGE_TOKEN_TTL),
            now=now,
        )

        # Notify the currently active address even if delivery to the new
        # address later fails; account notifications are best-effort.
        await self._send_old_address_notice(
            str(current["email"]), normalized_email
        )
        return await self._emails.send_email_change_verification_email(
            to_email=normalized_email, token=raw_token
        )

    async def confirm_change(self, raw_token: str) -> str:
        """Consume a valid token and set the new address as verified."""
        token_hash = hash_token(raw_token)
        row = await self._changes.find_by_token_hash(token_hash)
        now = to_iso(utc_now())
        if (
            row is None
            or row["used_at"] is not None
            or str(row["expires_at"]) <= now
        ):
            raise InvalidEmailChangeTokenError

        user_id = str(row["user_id"])
        new_email = normalize_email(str(row["new_email"]))
        existing = await self._users.find_by_email(new_email)
        if existing is not None and str(existing["id"]) != user_id:
            result = await self._changes.confirm(
                token_id=str(row["id"]),
                user_id=user_id,
                token_hash=token_hash,
                now=now,
            )
            if result == "invalid":
                raise InvalidEmailChangeTokenError
            raise DuplicateEmailError

        result = await self._changes.confirm(
            token_id=str(row["id"]),
            user_id=user_id,
            token_hash=token_hash,
            now=now,
        )
        if result == "invalid":
            raise InvalidEmailChangeTokenError
        if result == "email_in_use":
            raise DuplicateEmailError

        profile = await self._users.get_public(user_id)
        if profile is not None and self._webhooks is not None:
            await self._webhooks.emit(
                "user.updated",
                {**dict(profile), "changed_fields": ["email"]},
            )
        return user_id

    async def _send_old_address_notice(
        self, old_email: str, new_email: str
    ) -> None:
        """Send a best-effort security notice to the active address."""
        with contextlib.suppress(EmailDeliveryError):
            await self._emails.send_email_change_notice(
                to_email=old_email, new_email=new_email
            )
