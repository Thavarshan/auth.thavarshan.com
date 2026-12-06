"""Error raised when a verification email cannot be delivered."""

from __future__ import annotations


class EmailDeliveryError(Exception):
    """Raised when a verification email could not be delivered.

    Registration treats this as a hard failure and removes the newly created
    user so the address can be used again in a later attempt.
    """
