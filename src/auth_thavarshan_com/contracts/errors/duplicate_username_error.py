"""Error raised when a username is already taken by another account."""

from __future__ import annotations


class DuplicateUsernameError(Exception):
    """Raised when a username is already in use by a different account.

    Services check first and return a friendly error.
    The database constraint handles races between concurrent updates
    or registrations.
    """
