"""Verification email payload construction and Resend transport.

The Worker fetch API is preferred when available; local Python execution uses
the standard library transport in a worker thread.
"""

from __future__ import annotations

import asyncio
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
