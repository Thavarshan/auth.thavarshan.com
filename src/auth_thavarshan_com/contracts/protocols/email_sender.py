"""Email delivery contract.

The registration flow depends only on this boundary. Production supplies a
Resend-backed adapter, while tests replace it with an in-memory outbox.
"""

from __future__ import annotations

from typing import Protocol


class EmailSender(Protocol):
    """Boundary for sending verification emails."""

    async def send_verification_email(
        self, *, to_email: str, token: str
    ) -> bool:
        """Send a verification email and report whether delivery was tried.

        Args:
            to_email: Recipient address.
            token: Raw verification token to embed in the link.

        Returns:
            ``True`` when an email was submitted to the provider, or ``False``
            when development mode intentionally skipped delivery.
        """
        ...
