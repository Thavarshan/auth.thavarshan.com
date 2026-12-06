"""Resend-backed email sender."""

from __future__ import annotations

from typing import Any

from auth_thavarshan_com.services import email_delivery


class ResendEmailSender:
    """Send verification emails through Resend."""

    def __init__(self, env: Any) -> None:
        self._env = env

    async def send_verification_email(
        self, *, to_email: str, token: str
    ) -> bool:
        """Send a verification email through the Resend adapter."""
        return await email_delivery.send_verification_email(
            self._env, to_email=to_email, token=token
        )
