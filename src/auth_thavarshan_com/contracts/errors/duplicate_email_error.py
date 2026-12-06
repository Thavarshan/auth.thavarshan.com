"""Error raised when an email address is already registered."""

from __future__ import annotations


class DuplicateEmailError(Exception):
    """Raised when registration uses an email address already in use.

    The service checks first for a friendly error, then relies on the database
    unique constraint to close the race between concurrent registrations.
    """
