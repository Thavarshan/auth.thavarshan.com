"""Error raised when a username is already taken by another account."""

from __future__ import annotations


class DuplicateUsernameError(Exception):
    """Raised when a username is already in use by a different account.

    Services check first for a friendly error, then rely on the database
    unique constraint to close the race between concurrent updates or
    registrations.
    """
