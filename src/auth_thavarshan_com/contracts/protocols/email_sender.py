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

    async def send_email_change_verification_email(
        self, *, to_email: str, token: str
    ) -> bool:
        """Send a link to verify a newly requested email address."""
        ...

    async def send_invitation_email(self, *, to_email: str, token: str) -> bool:
        """Send a one-time password setup link to an invited user."""
        ...

    async def send_email_change_notice(
        self, *, to_email: str, new_email: str
    ) -> bool:
        """Notify the currently active address that a change was requested."""
        ...

    async def send_account_email(
        self,
        *,
        to_email: str,
        kind: str,
        changed_fields: tuple[str, ...] = (),
    ) -> bool:
        """Send a welcome, profile, deletion, or password-change notice.

        Args:
            to_email: Recipient address.
            kind: One of ``welcome``, ``profile_updated``,
                ``account_deleted``, or ``password_changed``.
            changed_fields: Profile fields a ``profile_updated``
                notice should name.

        Returns:
            ``True`` when submitted to the provider, or ``False``
            when development mode intentionally skipped delivery.
        """
        ...
