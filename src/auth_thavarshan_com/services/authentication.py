"""Authentication flow."""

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
from auth_thavarshan_com.services.sessions import start_session

if TYPE_CHECKING:
    from auth_thavarshan_com.contracts.protocols.session_repository import (
        SessionRepository,
    )
    from auth_thavarshan_com.contracts.protocols.user_repository import (
        UserRepository,
    )


async def authenticate(
    users: UserRepository,
    sessions: SessionRepository,
    *,
    email: str,
    password: str,
) -> tuple[dict[str, Any], str]:
    """Verify credentials and open a new session."""
    user = await users.find_by_email(email)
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
    await users.record_login(user_id, to_iso(now_dt))
    refresh_token = await start_session(sessions, user_id, now_dt=now_dt)
    return dict(user), refresh_token
