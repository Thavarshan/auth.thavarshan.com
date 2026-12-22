"""Account creation and the initial email-verification workflow.

Registration coordinates user persistence, one-time token storage, and email
delivery. Token persistence or configured delivery can fail.
If either fails, registration removes the new user.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from auth_thavarshan_com.contracts.errors.duplicate_email_error import (
    DuplicateEmailError,
)
from auth_thavarshan_com.contracts.errors.email_delivery_error import (
    EmailDeliveryError,
)
from auth_thavarshan_com.core.time import add_seconds, to_iso, utc_now
from auth_thavarshan_com.core.validation import (
    normalize_email,
)
from auth_thavarshan_com.security.tokens.constants import (
    VERIFICATION_TOKEN_SECONDS,
)
from auth_thavarshan_com.security.tokens.opaque import (
    generate_verification_token,
    hash_token,
)
from auth_thavarshan_com.services.user_creation import (
    create_user_with_generated_username,
)

if TYPE_CHECKING:
    from auth_thavarshan_com.contracts.protocols import (
        EmailSender,
        UserRepository,
        VerificationRepository,
    )
    from auth_thavarshan_com.contracts.protocols.password_hasher import (
        PasswordHasher,
    )
    from auth_thavarshan_com.services.webhooks import WebhookService


class RegistrationService:
    """Create accounts and start email verification.

    Dependencies are expressed as protocols so the workflow does not depend on
    a particular database or email provider.
    """

    def __init__(
        self,
        users: UserRepository,
        verifications: VerificationRepository,
        email_sender: EmailSender,
        password_hasher: PasswordHasher,
        webhooks: WebhookService | None = None,
    ) -> None:
        """Connect user creation, verification, email, and optional webhooks."""
        self._users = users
        self._verifications = verifications
        self._email_sender = email_sender
        self._password_hasher = password_hasher
        self._webhooks = webhooks

    async def register(
        self,
        *,
        first_name: str,
        last_name: str,
        email: str,
        phone: str,
        password: str,
        date_of_birth: str | None,
    ) -> tuple[dict[str, Any], bool]:
        """Create an unverified user and send its verification link.

        Returns the public user representation and whether delivery was
        attempted; development-mode logging may intentionally skip delivery.
        """
        normalized_email = normalize_email(email)

        if await self._users.find_by_email(normalized_email) is not None:
            raise DuplicateEmailError

        now_dt = utc_now()
        now = to_iso(now_dt)
        password_hash = await self._password_hasher.hash_password(password)
        user_id = await create_user_with_generated_username(
            self._users,
            first_name=first_name,
            last_name=last_name,
            email=normalized_email,
            phone=phone,
            password_hash=password_hash,
            date_of_birth=date_of_birth,
            now=now,
        )

        token = generate_verification_token()
        expires_at = to_iso(add_seconds(now_dt, VERIFICATION_TOKEN_SECONDS))
        try:
            await self._verifications.create(
                user_id=user_id,
                token_hash=hash_token(token),
                expires_at=expires_at,
                now=now,
            )
        except Exception:
            await self._users.delete(user_id)
            raise

        try:
            sent = await self._email_sender.send_verification_email(
                to_email=normalized_email, token=token
            )
        except EmailDeliveryError:
            await self._users.delete(user_id)
            raise
        user = await self._users.get_public(user_id)
        if user is None:
            raise RuntimeError("User disappeared after creation")
        if self._webhooks is not None:
            await self._webhooks.emit("user.created", dict(user))
        return dict(user), sent
