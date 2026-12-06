"""Error raised when a requested user does not exist."""

from __future__ import annotations


class UserNotFoundError(Exception):
    """Raised when a user does not exist.

    Access-token subjects are checked against the database on profile
    operations, so a deleted user produces this error even with a valid token.
    """
