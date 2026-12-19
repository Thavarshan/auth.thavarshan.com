"""Verification email payload construction and Resend transport.

The Worker fetch API is preferred when available; local Python execution uses
the standard library transport in a worker thread.
"""

from __future__ import annotations

import asyncio
import html
import importlib
import json
import logging
from typing import Any
from urllib.parse import quote
from urllib.request import Request as UrlRequest
from urllib.request import urlopen

from auth_thavarshan_com.contracts.errors.email_delivery_error import (
    EmailDeliveryError,
)
from auth_thavarshan_com.core.environment import env_value
from auth_thavarshan_com.core.observability import log_event

logger = logging.getLogger(__name__)

RESEND_ENDPOINT = "https://api.resend.com/emails"


def is_development(env: Any) -> bool:
    """Return whether the worker is running outside production."""
    environment = env_value(env, "ENVIRONMENT", "production") or "production"
    return environment.lower() in {"development", "local", "test"}


def verification_url(env: Any, token: str) -> str:
    """Build the configured frontend URL with a safely encoded token."""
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


def email_change_verification_url(env: Any, token: str) -> str:
    """Build the configured frontend URL for confirming an email change."""
    base = (
        env_value(
            env,
            "EMAIL_CHANGE_VERIFICATION_URL",
            "https://auth.thavarshan.com/change-email",
        )
        or "https://auth.thavarshan.com/change-email"
    )
    separator = "&" if "?" in base else "?"
    return f"{base}{separator}token={quote(token, safe='')}"


def invitation_setup_url(env: Any, token: str) -> str:
    """Build the configured frontend URL for choosing an invited password."""
    base = (
        env_value(
            env,
            "INVITATION_SETUP_URL",
            "https://auth.thavarshan.com/setup-password",
        )
        or "https://auth.thavarshan.com/setup-password"
    )
    separator = "&" if "?" in base else "?"
    return f"{base}{separator}token={quote(token, safe='')}"


def _post_resend_stdlib(api_key: str, payload: dict[str, Any]) -> None:
    """Send a JSON email request through the standard-library HTTP client."""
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
    """Send the payload using Worker fetch or the local stdlib fallback."""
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
    """Send a verification link or log it in an explicitly non-production mode.

    Returns ``False`` only when development configuration intentionally skips
    provider delivery; missing production credentials and transport failures
    raise ``EmailDeliveryError``.
    """
    api_key = env_value(env, "RESEND_API_KEY")
    sender = env_value(env, "EMAIL_FROM")
    url = verification_url(env, token)
    if not api_key or not sender:
        if is_development(env):
            logger.warning("Development email verification URL: %s", url)
            return False
        log_event(
            logger,
            "email.delivery_failed",
            level=logging.WARNING,
            fields={"reason": "not_configured"},
        )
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
    try:
        await _post_resend(api_key, payload)
    except EmailDeliveryError:
        log_event(
            logger,
            "email.delivery_failed",
            level=logging.WARNING,
            fields={"reason": "transport_failed"},
        )
        raise
    return True


async def send_email_change_verification_email(
    env: Any, *, to_email: str, token: str
) -> bool:
    """Deliver a one-time email-change confirmation link."""
    api_key = env_value(env, "RESEND_API_KEY")
    sender = env_value(env, "EMAIL_FROM")
    url = email_change_verification_url(env, token)
    if not api_key or not sender:
        if is_development(env):
            logger.warning("Development email-change verification URL: %s", url)
            return False
        log_event(
            logger,
            "email.delivery_failed",
            level=logging.WARNING,
            fields={"reason": "not_configured", "kind": "email_change"},
        )
        raise EmailDeliveryError("Email delivery is not configured")
    payload: dict[str, Any] = {
        "from": sender,
        "to": [to_email],
        "subject": "Confirm your new email address",
        "text": (
            "Confirm your new email address by opening this link:\n\n"
            f"{url}\n\n"
            "Your current address will remain active until you confirm. "
            "If you did not request this change, ignore this message."
        ),
        "html": (
            "<p>Confirm your new email address by opening this link:</p>"
            f'<p><a href="{url}">{url}</a></p>'
            "<p>Your current address will remain active until you confirm. "
            "If you did not request this change, ignore this message.</p>"
        ),
    }
    try:
        await _post_resend(api_key, payload)
    except EmailDeliveryError:
        log_event(
            logger,
            "email.delivery_failed",
            level=logging.WARNING,
            fields={"reason": "transport_failed", "kind": "email_change"},
        )
        raise
    return True


async def send_email_change_notice(
    env: Any, *, to_email: str, new_email: str
) -> bool:
    """Notify the active address that a new address was requested."""
    api_key = env_value(env, "RESEND_API_KEY")
    sender = env_value(env, "EMAIL_FROM")
    if not api_key or not sender:
        if is_development(env):
            logger.info("Development email-change notice skipped")
            return False
        log_event(
            logger,
            "email.delivery_failed",
            level=logging.WARNING,
            fields={"reason": "not_configured", "kind": "email_change_notice"},
        )
        raise EmailDeliveryError("Email delivery is not configured")
    text = (
        f"A request was made to change this account's email address to "
        f"{new_email}.\n\nThe current address remains active until the new "
        "address is verified. If you did not request this change, secure "
        "your account immediately."
    )
    html_copy = (
        "<p>A request was made to change this account's email address to "
        f"{html.escape(new_email, quote=True)}.</p>"
        "<p>The current address remains active until the new address is "
        "verified. If you did not request this change, secure your account "
        "immediately.</p>"
    )
    payload: dict[str, Any] = {
        "from": sender,
        "to": [to_email],
        "subject": "An email address change was requested",
        "text": text,
        "html": html_copy,
    }
    try:
        await _post_resend(api_key, payload)
    except EmailDeliveryError:
        log_event(
            logger,
            "email.delivery_failed",
            level=logging.WARNING,
            fields={
                "reason": "transport_failed",
                "kind": "email_change_notice",
            },
        )
        raise
    return True


async def send_invitation_email(env: Any, *, to_email: str, token: str) -> bool:
    """Send a one-time invitation link for setting an account password."""
    api_key = env_value(env, "RESEND_API_KEY")
    sender = env_value(env, "EMAIL_FROM")
    if not api_key or not sender:
        if is_development(env):
            logger.info(
                "Development invitation setup URL: %s",
                invitation_setup_url(env, token),
            )
            return False
        log_event(
            logger,
            "email.delivery_failed",
            level=logging.WARNING,
            fields={"reason": "not_configured", "kind": "invitation"},
        )
        raise EmailDeliveryError("Email delivery is not configured")

    url = invitation_setup_url(env, token)
    payload: dict[str, Any] = {
        "from": sender,
        "to": [to_email],
        "subject": "You have been invited",
        "text": (
            "You have been invited to create an account. Choose your password "
            "using this one-time link within 72 hours:\n\n"
            f"{url}\n\nIf you were not expecting this invitation, ignore it."
        ),
        "html": (
            "<p>You have been invited to create an account. Choose your "
            "password using this one-time link within 72 hours:</p>"
            f'<p><a href="{html.escape(url, quote=True)}">'
            f"{html.escape(url)}</a></p>"
            "<p>If you were not expecting this invitation, ignore it.</p>"
        ),
    }
    try:
        await _post_resend(api_key, payload)
    except EmailDeliveryError:
        log_event(
            logger,
            "email.delivery_failed",
            level=logging.WARNING,
            fields={"reason": "transport_failed", "kind": "invitation"},
        )
        raise
    return True


def _account_email_copy(
    kind: str, changed_fields: tuple[str, ...]
) -> tuple[str, str, str]:
    """Return (subject, text, html) for an account notification email."""
    if kind == "welcome":
        subject = "Welcome to auth.thavarshan.com"
        text = (
            "Your email address has been verified and your account is "
            "ready to use.\n\nIf you did not create this account, ignore "
            "this message."
        )
    elif kind == "profile_updated":
        subject = "Your auth.thavarshan.com profile was updated"
        fields = ", ".join(changed_fields) or "profile"
        text = (
            f"Your profile was updated ({fields}).\n\nIf you did not "
            "make this change, secure your account immediately."
        )
    elif kind == "account_deleted":
        subject = "Your auth.thavarshan.com account was deleted"
        text = (
            "Your account has been permanently deleted, along with its "
            "sessions and verification tokens.\n\nIf you did not request "
            "this, contact support as soon as possible."
        )
    elif kind == "password_changed":
        subject = "Your auth.thavarshan.com password was changed"
        text = (
            "Your account password was changed, and all active sessions "
            "were signed out. If you did not make this change, contact "
            "support immediately."
        )
    else:
        raise ValueError(f"Unknown account email kind: {kind}")
    html = f"<p>{text.replace(chr(10) + chr(10), '</p><p>')}</p>"
    return subject, text, html


async def send_account_email(
    env: Any,
    *,
    to_email: str,
    kind: str,
    changed_fields: tuple[str, ...] = (),
) -> bool:
    """Send an account lifecycle or password-change notice email.

    Mirrors verification delivery semantics: development mode skips
    delivery and returns ``False``; missing production configuration
    and transport failures raise ``EmailDeliveryError`` after logging
    an ``email.delivery_failed`` event. Callers treat account notices
    as best-effort and swallow that error.
    """
    api_key = env_value(env, "RESEND_API_KEY")
    sender = env_value(env, "EMAIL_FROM")
    if not api_key or not sender:
        if is_development(env):
            logger.info("Development account email skipped: kind=%s", kind)
            return False
        log_event(
            logger,
            "email.delivery_failed",
            level=logging.WARNING,
            fields={"reason": "not_configured", "kind": kind},
        )
        raise EmailDeliveryError("Email delivery is not configured")

    subject, text, html = _account_email_copy(kind, changed_fields)
    payload: dict[str, Any] = {
        "from": sender,
        "to": [to_email],
        "subject": subject,
        "text": text,
        "html": html,
    }
    try:
        await _post_resend(api_key, payload)
    except EmailDeliveryError:
        log_event(
            logger,
            "email.delivery_failed",
            level=logging.WARNING,
            fields={"reason": "transport_failed", "kind": kind},
        )
        raise
    return True
