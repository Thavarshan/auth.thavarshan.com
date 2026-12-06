"""Duplicate email error."""

from __future__ import annotations


class DuplicateEmailError(Exception):
    """Raised when registration uses an email address already in use."""
