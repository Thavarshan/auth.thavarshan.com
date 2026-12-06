"""Invalid refresh-token error."""

from __future__ import annotations


class InvalidRefreshTokenError(Exception):
    """Raised when a refresh token cannot be used."""
