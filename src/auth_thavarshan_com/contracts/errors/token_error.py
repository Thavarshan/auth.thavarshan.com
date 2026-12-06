"""Error raised when an access token cannot be trusted."""

from __future__ import annotations


class TokenError(Exception):
    """Raised when an access token cannot be trusted.

    The token layer uses this for malformed headers, unknown key identifiers,
    invalid signatures, and missing or invalid claims.
    """
