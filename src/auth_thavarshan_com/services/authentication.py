"""Credential verification and authenticated session creation.

The service owns login policy and delegates persistence and refresh-token
lifecycle operations to their respective abstractions.
"""

from __future__ import annotations

import logging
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
from auth_thavarshan_com.core.observability import (
    email_fingerprint,
    log_event,
)
from auth_thavarshan_com.core.time import to_iso, utc_now

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from auth_thavarshan_com.contracts.protocols.password_hasher import (
        PasswordHasher,
    )
    from auth_thavarshan_com.contracts.protocols.user_repository import (
        UserRepository,
    )
    from auth_thavarshan_com.services.sessions import SessionService


class AuthenticationService:
    """Verify credentials and open refresh sessions.

    Unknown accounts follow the same password-verification path as known
    accounts to reduce timing differences during credential checks.
    """

    def __init__(
        self,
        users: UserRepository,
        sessions: SessionService,
        password_hasher: PasswordHasher,
    ) -> None:
        """Connect user lookup to session creation."""
        self._users = users
        self._sessions = sessions
        self._password_hasher = password_hasher

    async def authenticate(
        self, *, email: str, password: str
    ) -> tuple[dict[str, Any], str]:
        """Verify an eligible account and return its public data and token.

        A successful check records the login timestamp before opening a new
        refresh session. Inactive and unverified accounts are rejected.
        """
        user = await self._users.find_by_email(email)
        fingerprint = email_fingerprint(email)

        if user is None:
            await self._password_hasher.verify_password(password, None)
            self._login_failed("unknown_account", fingerprint)
            raise InvalidCredentialsError
        if not await self._password_hasher.verify_password(
            password, str(user["password_hash"])
        ):
            self._login_failed(
                "bad_password", fingerprint, user_id=str(user["id"])
            )
            raise InvalidCredentialsError
        if not int(user["is_active"]):
            self._login_failed(
                "account_inactive", fingerprint, user_id=str(user["id"])
            )
            raise InactiveAccountError
        if user["email_verified_at"] is None:
            self._login_failed(
                "email_not_verified", fingerprint, user_id=str(user["id"])
            )
            raise EmailNotVerifiedError

        user_id = str(user["id"])
        now_dt = utc_now()
        await self._users.record_login(user_id, to_iso(now_dt))
        refresh_token = await self._sessions.start_session(
            user_id, now_dt=now_dt
        )
        log_event(
            logger,
            "auth.login_succeeded",
            fields={"user_id": user_id, "email_hash": fingerprint},
        )
        return dict(user), refresh_token

    @staticmethod
    def _login_failed(
        reason: str, fingerprint: str, *, user_id: str | None = None
    ) -> None:
        """Emit a queryable login-failure event without secrets or raw email."""
        fields: dict[str, str | None] = {
            "reason": reason,
            "email_hash": fingerprint,
            "user_id": user_id,
        }
        log_event(
            logger, "auth.login_failed", level=logging.WARNING, fields=fields
        )
