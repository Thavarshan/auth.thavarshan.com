"""Error raised when a verification email cannot be delivered."""

from __future__ import annotations


class EmailDeliveryError(Exception):
    """Raised when a verification email could not be delivered.

    Registration treats this error as a hard failure.
    It removes the new user so a later attempt can use the address.
    """
