"""Registration flow."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from auth_thavarshan_com.contracts.errors.duplicate_email_error import (
    DuplicateEmailError,
)
from auth_thavarshan_com.contracts.errors.email_delivery_error import (
    EmailDeliveryError,
)
from auth_thavarshan_com.core.passwords import hash_password
from auth_thavarshan_com.core.time import add_seconds, to_iso, utc_now
from auth_thavarshan_com.core.validation import (
    is_unique_violation,
    normalize_email,
)
from auth_thavarshan_com.security.tokens.constants import (
    VERIFICATION_TOKEN_SECONDS,
)
from auth_thavarshan_com.security.tokens.opaque import (
    generate_verification_token,
    hash_token,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from auth_thavarshan_com.contracts.protocols import (
        EmailSender,
        UserRepository,
        VerificationRepository,
    )


async def register_user(
    users: UserRepository,
    verifications: VerificationRepository,
    email_sender: EmailSender,
    *,
    first_name: str,
    last_name: str,
    email: str,
    phone: str,
    password: str,
    date_of_birth: str | None,
) -> tuple[dict[str, Any], bool]:
    """Create an unverified user and send an email verification message."""
    normalized_email = normalize_email(email)
    if await users.find_by_email(normalized_email) is not None:
        raise DuplicateEmailError
    now_dt = utc_now()
    now = to_iso(now_dt)
    password_hash = hash_password(password)
    try:
        user_id = await users.create(
            first_name=first_name,
            last_name=last_name,
            email=normalized_email,
            phone=phone,
            password_hash=password_hash,
            date_of_birth=date_of_birth,
            now=now,
        )
    except Exception as exc:
        if is_unique_violation(exc):
            raise DuplicateEmailError from exc
        raise
    token = generate_verification_token()
    expires_at = to_iso(add_seconds(now_dt, VERIFICATION_TOKEN_SECONDS))
    try:
        await verifications.create(
            user_id=user_id,
            token_hash=hash_token(token),
            expires_at=expires_at,
            now=now,
        )
    except Exception:
        await users.delete(user_id)
        raise
    try:
        sent = await email_sender.send_verification_email(
            to_email=normalized_email, token=token
        )
    except EmailDeliveryError:
        await users.delete(user_id)
        raise
    user = await users.get_public(user_id)
    if user is None:
        raise RuntimeError("User disappeared after creation")
    return _as_dict(user), sent


def _as_dict(user: Mapping[str, Any]) -> dict[str, Any]:
    return dict(user)
