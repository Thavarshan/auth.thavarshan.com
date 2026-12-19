"""Create invitations, resend setup links, and set passwords from tokens."""

from __future__ import annotations

import contextlib
import uuid
from typing import TYPE_CHECKING, Any

from auth_thavarshan_com.contracts.errors import (
    DuplicateEmailError,
    DuplicateUsernameError,
    EmailDeliveryError,
    InvalidPasswordSetupTokenError,
    InvitationAlreadyAcceptedError,
    InvitationNotFoundError,
)
from auth_thavarshan_com.core.passwords import (
    hash_password,
    validate_password_strength,
)
from auth_thavarshan_com.core.time import add_seconds, to_iso, utc_now
from auth_thavarshan_com.core.validation import (
    RESERVED_USERNAMES,
    is_unique_violation,
    normalize_email,
    username_base,
    username_candidate,
)
from auth_thavarshan_com.security.tokens.constants import (
    INVITATION_TOKEN_SECONDS,
)
from auth_thavarshan_com.security.tokens.opaque import (
    generate_verification_token,
    hash_token,
)

if TYPE_CHECKING:
    from auth_thavarshan_com.contracts.protocols import (
        EmailSender,
        InvitationRepository,
        UserRepository,
    )
    from auth_thavarshan_com.services.webhooks import WebhookService


class InvitationService:
    """Manage invitation lifecycle and invited-user password setup."""

    def __init__(
        self,
        users: UserRepository,
        invitations: InvitationRepository,
        emails: EmailSender,
        webhooks: WebhookService | None = None,
    ) -> None:
        self._users = users
        self._invitations = invitations
        self._emails = emails
        self._webhooks = webhooks

    async def invite(
        self,
        *,
        first_name: str,
        last_name: str,
        email: str,
        phone: str,
        date_of_birth: str | None,
    ) -> tuple[str, dict[str, Any], bool]:
        """Create a user with an unknown random password and send an invite."""
        normalized_email = normalize_email(email)
        if await self._users.find_by_email(normalized_email) is not None:
            raise DuplicateEmailError

        now_dt = utc_now()
        now = to_iso(now_dt)
        # The invitee cannot authenticate with this randomly generated value.
        password_hash = hash_password(generate_verification_token())
        user_id = await self._create_user(
            first_name=first_name,
            last_name=last_name,
            email=normalized_email,
            phone=phone,
            password_hash=password_hash,
            date_of_birth=date_of_birth,
            now=now,
        )
        invitation_id = str(uuid.uuid4())
        raw_token = generate_verification_token()
        try:
            await self._invitations.create(
                invitation_id=invitation_id,
                user_id=user_id,
                token_hash=hash_token(raw_token),
                expires_at=to_iso(
                    add_seconds(now_dt, INVITATION_TOKEN_SECONDS)
                ),
                now=now,
            )
            sent = await self._emails.send_invitation_email(
                to_email=normalized_email, token=raw_token
            )
        except Exception:
            await self._users.delete(user_id)
            raise

        user = await self._users.get_public(user_id)
        if user is None:
            raise RuntimeError("Invited user disappeared after creation")
        if self._webhooks is not None:
            await self._webhooks.emit("user.created", dict(user))
        return invitation_id, dict(user), sent

    async def resend(self, invitation_id: str) -> tuple[str, bool]:
        """Replace a pending setup token and email its new link."""
        invitation = await self._invitations.find_by_id(invitation_id)
        if invitation is None:
            raise InvitationNotFoundError
        if invitation["used_at"] is not None:
            raise InvitationAlreadyAcceptedError

        now_dt = utc_now()
        now = to_iso(now_dt)
        raw_token = generate_verification_token()
        replaced = await self._invitations.replace_token(
            invitation_id=invitation_id,
            token_hash=hash_token(raw_token),
            expires_at=to_iso(add_seconds(now_dt, INVITATION_TOKEN_SECONDS)),
            now=now,
        )
        if not replaced:
            # A password setup may have won a race with this resend.
            raise InvitationAlreadyAcceptedError
        email = str(invitation["email"])
        sent = await self._emails.send_invitation_email(
            to_email=email, token=raw_token
        )
        return email, sent

    async def setup_password(self, raw_token: str, password: str) -> str:
        """Consume a valid link, set the password, and verify the email."""
        validate_password_strength(password)
        now = to_iso(utc_now())
        password_hash = hash_password(password)
        token_hash = hash_token(raw_token)
        user_id = await self._invitations.set_password(
            token_hash=token_hash, password_hash=password_hash, now=now
        )
        if user_id is None:
            raise InvalidPasswordSetupTokenError

        profile = await self._users.get_public(user_id)
        if profile is not None:
            if self._webhooks is not None:
                await self._webhooks.emit("user.verified", dict(profile))
            with contextlib.suppress(EmailDeliveryError):
                await self._emails.send_account_email(
                    to_email=str(profile["email"]), kind="welcome"
                )
        return user_id

    async def _create_user(
        self,
        *,
        first_name: str,
        last_name: str,
        email: str,
        phone: str,
        password_hash: str,
        date_of_birth: str | None,
        now: str,
    ) -> str:
        """Insert a user with the same generated-username rules as signup."""
        base = username_base(first_name, last_name)
        candidate = base
        suffix = 2
        while candidate in RESERVED_USERNAMES or (
            await self._users.find_by_username(candidate) is not None
        ):
            candidate = username_candidate(base, suffix)
            suffix += 1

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
