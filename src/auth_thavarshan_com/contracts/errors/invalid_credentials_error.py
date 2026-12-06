"""Error raised when supplied credentials are incorrect."""

from __future__ import annotations


class InvalidCredentialsError(Exception):
    """Raised when email or password is incorrect.

    The public response deliberately does not distinguish between an unknown
    email address and a wrong password.
    """
