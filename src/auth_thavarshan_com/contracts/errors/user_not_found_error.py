"""Error raised when a requested user does not exist."""

from __future__ import annotations


class UserNotFoundError(Exception):
    """Raised when a user does not exist.

    Profile operations check access-token subjects against the database.
    A deleted user therefore triggers this error, even with a valid token.
    """
