"""Error raised when a refresh token cannot be used."""

from __future__ import annotations


class InvalidRefreshTokenError(Exception):
    """Raised when a refresh token is missing, expired, or inactive.

    Reuse of an already-rotated token is reported separately so the service can
    revoke the entire session family.
    """
