"""Single-use email verification token consumption.

Hash tokens before lookup.
The repository consumes each token atomically.
Expired, used, or concurrently submitted tokens cannot verify an account again.
"""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING, Any

from auth_thavarshan_com.contracts.errors import (
    EmailDeliveryError,
    InvalidVerificationTokenError,
)
from auth_thavarshan_com.core.time import to_iso, utc_now
from auth_thavarshan_com.security.tokens.opaque import hash_token

if TYPE_CHECKING:
    from collections.abc import Mapping

    from auth_thavarshan_com.contracts.protocols import (
        EmailSender,
        UserRepository,
        VerificationRepository,
    )
    from auth_thavarshan_com.services.webhooks import WebhookService


class VerificationService:
    """Consume verification tokens and verify email addresses.

    The service checks token state and delegates the final conditional update
    to the verification repository to guard against concurrent requests.
    """

    def __init__(
        self,
        verifications: VerificationRepository,
        users: UserRepository | None = None,
        webhooks: WebhookService | None = None,
        emails: EmailSender | None = None,
    ) -> None:
        """Connect token storage with optional users, webhooks, and email."""
        self._verifications = verifications
        self._users = users
        self._webhooks = webhooks
        self._emails = emails

    async def verify_email(self, raw_token: str) -> str:
        """Consume a valid token and return the verified user's identifier."""
        token_hash = hash_token(raw_token)
        row = await self._verifications.find_by_token_hash(token_hash)
        now = to_iso(utc_now())

        if (
            row is None
            or row["used_at"] is not None
            or str(row["expires_at"]) <= now
        ):
            raise InvalidVerificationTokenError
        token_id = str(row["id"])
        user_id = str(row["user_id"])
        consumed = await self._verifications.consume(
            token_id=token_id, user_id=user_id, now=now
        )
        if not consumed:
            raise InvalidVerificationTokenError

        if self._users is not None:
            profile = await self._users.get_public(user_id)
            if profile is not None:
                if self._webhooks is not None:
                    await self._webhooks.emit("user.verified", dict(profile))
                await self._send_welcome(dict(profile))

        return user_id

    async def _send_welcome(self, profile: Mapping[str, Any]) -> None:
        """Best-effort welcome email; failures are already logged."""
        if self._emails is None:
            return
        with contextlib.suppress(EmailDeliveryError):
            await self._emails.send_account_email(
                to_email=str(profile["email"]), kind="welcome"
            )
