"""Credential verification and authenticated session creation.

The service owns login policy and delegates persistence and refresh-token
lifecycle operations to their respective abstractions.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from auth_thavarshan_com.contracts.errors.email_not_verified_error import (
    EmailNotVerifiedError,
)
from auth_thavarshan_com.contracts.errors.inactive_account_error import (
    InactiveAccountError,
)
from auth_thavarshan_com.contracts.errors.invalid_credentials_error import (
    InvalidCredentialsError,
)
from auth_thavarshan_com.core.passwords import (
    DUMMY_PASSWORD_HASH,
    verify_password,
)
from auth_thavarshan_com.core.time import to_iso, utc_now

if TYPE_CHECKING:
    from auth_thavarshan_com.contracts.protocols.user_repository import (
        UserRepository,
    )
    from auth_thavarshan_com.services.sessions import SessionService


class AuthenticationService:
    """Verify credentials and open refresh sessions.

    Unknown accounts follow the same password-verification path as known
    accounts to reduce timing differences during credential checks.
    """

    def __init__(self, users: UserRepository, sessions: SessionService) -> None:
        self._users = users
        self._sessions = sessions

    async def authenticate(
        self, *, email: str, password: str
    ) -> tuple[dict[str, Any], str]:
        """Verify an eligible account and return its public data and token.

        A successful check records the login timestamp before opening a new
        refresh session. Inactive and unverified accounts are rejected.
        """
        user = await self._users.find_by_email(email)

        if user is None:
            verify_password(password, DUMMY_PASSWORD_HASH)
            raise InvalidCredentialsError
        if not verify_password(password, user["password_hash"]):
            raise InvalidCredentialsError
        if not int(user["is_active"]):
            raise InactiveAccountError
        if user["email_verified_at"] is None:
            raise EmailNotVerifiedError

        user_id = str(user["id"])
        now_dt = utc_now()
        await self._users.record_login(user_id, to_iso(now_dt))
        refresh_token = await self._sessions.start_session(
            user_id, now_dt=now_dt
        )
        return dict(user), refresh_token
