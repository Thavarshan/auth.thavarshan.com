"""Access-token verification error."""

from __future__ import annotations


class TokenError(Exception):
    """Raised when an access token cannot be trusted."""
