"""Unverified email error."""

from __future__ import annotations


class EmailNotVerifiedError(Exception):
    """Raised when an account has not completed email verification."""
