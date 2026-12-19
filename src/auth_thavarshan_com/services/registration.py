"""Account creation and the initial email-verification workflow.

Registration coordinates user persistence, one-time token storage, and email
delivery. If token persistence or configured delivery fails, the new user is
removed so a partially completed registration is not left behind.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from auth_thavarshan_com.contracts.errors.duplicate_email_error import (
    DuplicateEmailError,
)
from auth_thavarshan_com.contracts.errors.duplicate_username_error import (
    DuplicateUsernameError,
)
from auth_thavarshan_com.contracts.errors.email_delivery_error import (
    EmailDeliveryError,
)
from auth_thavarshan_com.core.passwords import hash_password
from auth_thavarshan_com.core.time import add_seconds, to_iso, utc_now
from auth_thavarshan_com.core.validation import (
    RESERVED_USERNAMES,
    is_unique_violation,
    normalize_email,
    username_base,
    username_candidate,
)
from auth_thavarshan_com.security.tokens.constants import (
    VERIFICATION_TOKEN_SECONDS,
)
from auth_thavarshan_com.security.tokens.opaque import (
    generate_verification_token,
    hash_token,
)

if TYPE_CHECKING:
    from auth_thavarshan_com.contracts.protocols import (
        EmailSender,
        UserRepository,
        VerificationRepository,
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
        webhooks: WebhookService | None = None,
    ) -> None:
        self._users = users
        self._verifications = verifications
        self._email_sender = email_sender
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
        password_hash = hash_password(password)
        username, next_suffix = await self._available_username(
            first_name, last_name
        )
        user_id = await self._create_with_username(
            username=username,
            next_suffix=next_suffix,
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

    async def _available_username(
        self, first_name: str, last_name: str
    ) -> tuple[str, int]:
        """Return the first generated candidate that is usable.

        Candidates are the slug of the full name, then the same slug with
        ``-2``, ``-3``, ... suffixes. Reserved handles are treated as taken.
        The returned suffix is the next one to try if inserting the chosen
        candidate loses a race against a concurrent registration.
        """
        base = username_base(first_name, last_name)
        candidate = base
        suffix = 2
        while candidate in RESERVED_USERNAMES or (
            await self._users.find_by_username(candidate) is not None
        ):
            candidate = username_candidate(base, suffix)
            suffix += 1
        return candidate, suffix

    async def _create_with_username(
        self,
        *,
        username: str,
        next_suffix: int,
        first_name: str,
        last_name: str,
        email: str,
        phone: str,
        password_hash: str,
        date_of_birth: str | None,
        now: str,
    ) -> str:
        """Insert the user, retrying with the next suffix on a username race.

        Two concurrent registrations with the same name can pick the same
        candidate; the database unique constraint rejects the loser, which
        then retries with the next numeric suffix. The two unique columns
        (email, username) are told apart by re-checking the email rather
        than by matching database error text, whose wording varies by
        backend: if the email now exists the violation was a duplicate
        email, otherwise it was the username race.
        """
        base = username_base(first_name, last_name)
        candidate = username
        suffix = next_suffix

        for _attempt in range(100):
            try:
                return await self._users.create(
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
                if await self._users.find_by_email(email) is not None:
                    raise DuplicateEmailError from exc
                candidate = username_candidate(base, suffix)
                suffix += 1
        raise DuplicateUsernameError
