"""Single-use email verification token consumption.

Tokens are hashed before lookup and atomically consumed by the repository so
expired, previously used, or concurrently submitted tokens cannot verify an
account again.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from auth_thavarshan_com.contracts.errors import (
    InvalidVerificationTokenError,
)
from auth_thavarshan_com.core.time import to_iso, utc_now
from auth_thavarshan_com.security.tokens.opaque import hash_token

if TYPE_CHECKING:
    from auth_thavarshan_com.contracts.protocols import (
        VerificationRepository,
    )


class VerificationService:
    """Consume verification tokens and verify email addresses.

    The service checks token state and delegates the final conditional update
    to the verification repository to guard against concurrent requests.
    """

    def __init__(self, verifications: VerificationRepository) -> None:
        self._verifications = verifications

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

        return user_id
