"""Registration, login, sessions, and email verification flows."""

from __future__ import annotations

import asyncio
import importlib
import json
import logging
import uuid
from typing import Any
from urllib.parse import quote
from urllib.request import Request as UrlRequest
from urllib.request import urlopen

from auth_thavarshan_com.database import (
    add_seconds,
    env_value,
    execute,
    execute_batch,
    fetch_one,
    result_changes,
    to_iso,
    utc_now,
)
from auth_thavarshan_com.passwords import (
    DUMMY_PASSWORD_HASH,
    hash_password,
    verify_password,
)
from auth_thavarshan_com.tokens import (
    REFRESH_TOKEN_SECONDS,
    VERIFICATION_TOKEN_SECONDS,
    generate_refresh_token,
    generate_verification_token,
    hash_token,
)
from auth_thavarshan_com.users import (
    create_user,
    delete_user,
    find_user_by_email,
    get_public_user,
    is_unique_violation,
    normalize_email,
    record_login,
)

logger = logging.getLogger(__name__)

RESEND_ENDPOINT = "https://api.resend.com/emails"


class DuplicateEmailError(Exception):
    """Raised when registration uses an email address already in use."""


class InvalidCredentialsError(Exception):
    """Raised when email or password is incorrect."""


class InactiveAccountError(Exception):
    """Raised when an account has been deactivated."""


class EmailNotVerifiedError(Exception):
    """Raised when an account has not completed email verification."""


class InvalidRefreshTokenError(Exception):
    """Raised when a refresh token cannot be used."""


class RefreshTokenReuseError(Exception):
    """Raised when a previously rotated refresh token is presented again."""


class InvalidVerificationTokenError(Exception):
    """Raised when an email verification token is invalid or expired."""


class EmailDeliveryError(Exception):
    """Raised when a verification email could not be delivered."""


def _is_development(env: Any) -> bool:
    environment = env_value(env, "ENVIRONMENT", "production") or "production"
    return environment.lower() in {"development", "local", "test"}


def _verification_url(env: Any, token: str) -> str:
    base = (
        env_value(
            env,
            "EMAIL_VERIFICATION_URL",
            "https://auth.thavarshan.com/verify-email",
        )
        or "https://auth.thavarshan.com/verify-email"
    )
    separator = "&" if "?" in base else "?"
    return f"{base}{separator}token={quote(token, safe='')}"


def _post_resend_stdlib(api_key: str, payload: dict[str, Any]) -> None:
    body = json.dumps(payload).encode("utf-8")
    request = UrlRequest(
        RESEND_ENDPOINT,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urlopen(request, timeout=10) as response:  # noqa: S310
            if response.status >= 400:
                raise EmailDeliveryError("Email delivery failed")
    except EmailDeliveryError:
        raise
    except Exception as exc:
        raise EmailDeliveryError("Email delivery failed") from exc


async def _post_resend(api_key: str, payload: dict[str, Any]) -> None:
    try:
        workers_module = importlib.import_module("workers")
    except ImportError:
        await asyncio.to_thread(_post_resend_stdlib, api_key, payload)
        return
    fetch: Any = workers_module.fetch
    try:
        response = await fetch(  # pragma: no cover
            RESEND_ENDPOINT,
            method="POST",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            body=json.dumps(payload),
        )
    except Exception as exc:  # pragma: no cover
        raise EmailDeliveryError("Email delivery failed") from exc
    if int(response.status) >= 400:  # pragma: no cover
        raise EmailDeliveryError("Email delivery failed")


async def send_verification_email(
    env: Any, *, to_email: str, token: str
) -> bool:
    """Send a verification email, returning whether delivery was attempted."""
    api_key = env_value(env, "RESEND_API_KEY")
    sender = env_value(env, "EMAIL_FROM")
    url = _verification_url(env, token)
    if not api_key or not sender:
        if _is_development(env):
            logger.warning("Development email verification URL: %s", url)
            return False
        raise EmailDeliveryError("Email delivery is not configured")
    payload: dict[str, Any] = {
        "from": sender,
        "to": [to_email],
        "subject": "Verify your email address",
        "text": (
            "Confirm your email address by opening this link:\n\n"
            f"{url}\n\n"
            "If you did not create an account, ignore this message."
        ),
        "html": (
            "<p>Confirm your email address by opening this link:</p>"
            f'<p><a href="{url}">{url}</a></p>'
            "<p>If you did not create an account, ignore this message.</p>"
        ),
    }
    await _post_resend(api_key, payload)
    return True


async def register_user(
    db: Any,
    env: Any,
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
    if await find_user_by_email(db, normalized_email) is not None:
        raise DuplicateEmailError
    now_dt = utc_now()
    now = to_iso(now_dt)
    password_hash = hash_password(password)
    try:
        user_id = await create_user(
            db,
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
    token_id = str(uuid.uuid4())
    expires_at = to_iso(add_seconds(now_dt, VERIFICATION_TOKEN_SECONDS))
    try:
        await execute(
            db,
            "INSERT INTO email_verification_tokens "
            "(id, user_id, token_hash, expires_at, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (token_id, user_id, hash_token(token), expires_at, now),
        )
    except Exception:
        await delete_user(db, user_id)
        raise
    try:
        sent = await send_verification_email(
            env, to_email=normalized_email, token=token
        )
    except EmailDeliveryError:
        await delete_user(db, user_id)
        raise
    user = await get_public_user(db, user_id)
    if user is None:
        raise RuntimeError("User disappeared after creation")
    return user, sent


async def authenticate(
    db: Any, *, email: str, password: str
) -> tuple[dict[str, Any], str]:
    """Verify credentials and open a new session."""
    user = await find_user_by_email(db, email)
    if user is None:
        verify_password(password, DUMMY_PASSWORD_HASH)
        raise InvalidCredentialsError
    if not verify_password(password, user["password_hash"]):
        raise InvalidCredentialsError
    if not int(user["is_active"]):
        raise InactiveAccountError
    if user["email_verified_at"] is None:
        raise EmailNotVerifiedError
    now_dt = utc_now()
    now = to_iso(now_dt)
    await record_login(db, str(user["id"]), now)
    refresh_token = await _start_session(
        db, user_id=str(user["id"]), family_id=None, now_dt=now_dt
    )
    return user, refresh_token


async def _start_session(
    db: Any,
    *,
    user_id: str,
    family_id: str | None,
    now_dt: Any,
) -> str:
    refresh_token = generate_refresh_token()
    session_id = str(uuid.uuid4())
    family = family_id or str(uuid.uuid4())
    now = to_iso(now_dt)
    expires_at = to_iso(add_seconds(now_dt, REFRESH_TOKEN_SECONDS))
    await execute(
        db,
        "INSERT INTO sessions "
        "(id, user_id, token_hash, family_id, expires_at, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            session_id,
            user_id,
            hash_token(refresh_token),
            family,
            expires_at,
            now,
        ),
    )
    return refresh_token


async def _revoke_family(db: Any, family_id: str, now: str) -> None:
    await execute(
        db,
        "UPDATE sessions SET revoked_at = ? "
        "WHERE family_id = ? AND revoked_at IS NULL",
        (now, family_id),
    )


async def rotate_refresh_token(db: Any, raw_token: str) -> tuple[str, str]:
    """Rotate a refresh token atomically and return (user_id, new token)."""
    token_hash = hash_token(raw_token)
    session = await fetch_one(
        db,
        "SELECT s.id, s.user_id, s.family_id, s.expires_at, s.revoked_at, "
        "u.is_active FROM sessions s "
        "JOIN users u ON u.id = s.user_id WHERE s.token_hash = ?",
        (token_hash,),
    )
    if session is None:
        raise InvalidRefreshTokenError
    now_dt = utc_now()
    now = to_iso(now_dt)
    family_id = str(session["family_id"])
    if session["revoked_at"] is not None:
        await _revoke_family(db, family_id, now)
        raise RefreshTokenReuseError
    if str(session["expires_at"]) <= now:
        raise InvalidRefreshTokenError
    if not int(session["is_active"]):
        await _revoke_family(db, family_id, now)
        raise InvalidRefreshTokenError
    new_token = generate_refresh_token()
    new_id = str(uuid.uuid4())
    new_expires = to_iso(add_seconds(now_dt, REFRESH_TOKEN_SECONDS))
    user_id = str(session["user_id"])
    old_id = str(session["id"])
    statements = [
        db.prepare(
            "INSERT INTO sessions "
            "(id, user_id, token_hash, family_id, expires_at, created_at) "
            "SELECT ?, ?, ?, ?, ?, ? WHERE EXISTS ("
            "SELECT 1 FROM sessions "
            "WHERE id = ? AND revoked_at IS NULL AND expires_at > ?)"
        ).bind(
            new_id,
            user_id,
            hash_token(new_token),
            family_id,
            new_expires,
            now,
            old_id,
            now,
        ),
        db.prepare(
            "UPDATE sessions SET revoked_at = ?, replaced_by_session_id = ? "
            "WHERE id = ? AND revoked_at IS NULL"
        ).bind(now, new_id, old_id),
    ]
    results = await execute_batch(db, statements)
    if result_changes(results[0]) != 1:
        await _revoke_family(db, family_id, now)
        raise RefreshTokenReuseError
    return user_id, new_token


async def revoke_session(db: Any, raw_token: str) -> None:
    """Revoke the session identified by a refresh token, if it exists."""
    await execute(
        db,
        "UPDATE sessions SET revoked_at = ? "
        "WHERE token_hash = ? AND revoked_at IS NULL",
        (to_iso(utc_now()), hash_token(raw_token)),
    )


async def revoke_all_sessions(db: Any, user_id: str) -> None:
    """Revoke every active session belonging to a user."""
    await execute(
        db,
        "UPDATE sessions SET revoked_at = ? "
        "WHERE user_id = ? AND revoked_at IS NULL",
        (to_iso(utc_now()), user_id),
    )


async def verify_email(db: Any, raw_token: str) -> str:
    """Consume a verification token and mark the user's email as verified."""
    token_hash = hash_token(raw_token)
    row = await fetch_one(
        db,
        "SELECT id, user_id, expires_at, used_at "
        "FROM email_verification_tokens WHERE token_hash = ?",
        (token_hash,),
    )
    now = to_iso(utc_now())
    if (
        row is None
        or row["used_at"] is not None
        or str(row["expires_at"]) <= now
    ):
        raise InvalidVerificationTokenError
    token_id = str(row["id"])
    user_id = str(row["user_id"])
    statements = [
        db.prepare(
            "UPDATE email_verification_tokens SET used_at = ? "
            "WHERE id = ? AND used_at IS NULL AND expires_at > ?"
        ).bind(now, token_id, now),
        db.prepare(
            "UPDATE users SET email_verified_at = ?, updated_at = ? "
            "WHERE id = ? AND email_verified_at IS NULL"
        ).bind(now, now, user_id),
        db.prepare(
            "UPDATE email_verification_tokens SET used_at = ? "
            "WHERE user_id = ? AND used_at IS NULL"
        ).bind(now, user_id),
    ]
    results = await execute_batch(db, statements)
    if result_changes(results[0]) != 1:
        raise InvalidVerificationTokenError
    return user_id
