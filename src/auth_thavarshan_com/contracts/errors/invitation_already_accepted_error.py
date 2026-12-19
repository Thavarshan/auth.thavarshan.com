"""Raised when an accepted invitation is resent."""

from __future__ import annotations


class InvitationAlreadyAcceptedError(Exception):
    """An invitation cannot be resent after password setup."""
