"""Raised when a user requests their current email address."""

from __future__ import annotations


class EmailUnchangedError(Exception):
    """The requested address is already the account's active address."""
