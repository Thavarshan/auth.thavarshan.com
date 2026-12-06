"""Error raised when an account is not active."""

from __future__ import annotations


class InactiveAccountError(Exception):
    """Raised when an account has been deactivated.

    Inactive users may still exist in the database, but they are denied login,
    profile access, and token refresh.
    """
