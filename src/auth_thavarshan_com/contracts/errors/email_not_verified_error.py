"""Error raised when an account has not verified its email address."""

from __future__ import annotations


class EmailNotVerifiedError(Exception):
    """Raised when an account has not completed email verification.

    Unverified accounts are created by registration but cannot log in until the
    verification token has been consumed.
    """
