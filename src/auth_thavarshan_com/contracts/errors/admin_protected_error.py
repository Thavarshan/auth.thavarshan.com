"""Admin-protected error."""

from __future__ import annotations


class AdminProtectedError(Exception):
    """Raised when an operation is blocked for a permanent admin."""
