"""Error raised when an email verification token is unusable."""

from __future__ import annotations


class InvalidVerificationTokenError(Exception):
    """Raised when an email verification token is invalid or expired.

    Tokens are single-use, so a previously consumed token also produces this
    error.
    """
