"""Raised when an email-change token is expired, used, or unknown."""

from __future__ import annotations


class InvalidEmailChangeTokenError(Exception):
    """Email-change confirmation cannot be completed with this token."""
