"""Raised when an invitation identifier does not exist."""

from __future__ import annotations


class InvitationNotFoundError(Exception):
    """The requested invitation could not be found."""
