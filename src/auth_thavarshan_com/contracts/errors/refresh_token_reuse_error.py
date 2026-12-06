"""Refresh-token reuse error."""

from __future__ import annotations


class RefreshTokenReuseError(Exception):
    """Raised when a previously rotated refresh token is presented again."""
