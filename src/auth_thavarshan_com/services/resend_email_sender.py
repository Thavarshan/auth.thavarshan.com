"""EmailSender adapter backed by the Resend delivery implementation.

This adapter separates the application service contract from transport details.
It passes the request's Worker environment to the delivery module.
"""

from __future__ import annotations

from typing import Any

from auth_thavarshan_com.services import email_delivery


class ResendEmailSender:
    """Implement the verification-email contract using Resend."""

    def __init__(self, env: Any) -> None:
        """Store the Worker environment used by Resend."""
        self._env = env

    async def send_verification_email(
        self, *, to_email: str, token: str
    ) -> bool:
        """Deliver a verification message and report whether it was sent."""
        return await email_delivery.send_verification_email(
            self._env, to_email=to_email, token=token
        )

    async def send_email_change_verification_email(
        self, *, to_email: str, token: str
    ) -> bool:
        """Deliver the email-change verification message."""
        return await email_delivery.send_email_change_verification_email(
            self._env, to_email=to_email, token=token
        )

    async def send_invitation_email(self, *, to_email: str, token: str) -> bool:
        """Deliver an invitation password setup link."""
        return await email_delivery.send_invitation_email(
            self._env, to_email=to_email, token=token
        )

    async def send_email_change_notice(
        self, *, to_email: str, new_email: str
    ) -> bool:
        """Notify the current address about the requested change."""
        return await email_delivery.send_email_change_notice(
            self._env, to_email=to_email, new_email=new_email
        )

    async def send_account_email(
        self,
        *,
        to_email: str,
        kind: str,
        changed_fields: tuple[str, ...] = (),
    ) -> bool:
        """Deliver an account notice and report whether it was sent."""
        return await email_delivery.send_account_email(
            self._env,
            to_email=to_email,
            kind=kind,
            changed_fields=changed_fields,
        )
