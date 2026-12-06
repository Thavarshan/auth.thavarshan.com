"""Invalid verification-token error."""

from __future__ import annotations


class InvalidVerificationTokenError(Exception):
    """Raised when an email verification token is invalid or expired."""
