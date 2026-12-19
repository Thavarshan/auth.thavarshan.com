"""Error raised when an email address is already registered."""

from __future__ import annotations


class DuplicateEmailError(Exception):
    """Raised when registration uses an email address already in use.

    The service checks first and returns a friendly error.
    The database constraint handles races between concurrent registrations.
    """
