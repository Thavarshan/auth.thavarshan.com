"""Raised when a password setup token is expired, used, or unknown."""

from __future__ import annotations


class InvalidPasswordSetupTokenError(Exception):
    """Password setup cannot be completed with this token."""
