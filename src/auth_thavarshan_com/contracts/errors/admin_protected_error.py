"""Error raised when a permanent admin account is protected."""

from __future__ import annotations


class AdminProtectedError(Exception):
    """Raised when an operation is blocked for a permanent admin.

    Admins are intentionally protected from deletion, deactivation, and
    demotion so an installation cannot accidentally lose its administrator.
    """
