"""Email delivery error."""

from __future__ import annotations


class EmailDeliveryError(Exception):
    """Raised when a verification email could not be delivered."""
