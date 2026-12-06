"""Email delivery contract."""

from __future__ import annotations

from typing import Protocol


class EmailSender(Protocol):
    """Boundary for sending verification emails."""

    async def send_verification_email(
        self, *, to_email: str, token: str
    ) -> bool:
        """Send a verification email and report whether delivery was tried."""
        ...
