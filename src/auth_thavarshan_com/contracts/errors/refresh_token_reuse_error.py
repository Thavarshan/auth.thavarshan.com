"""Error raised when a rotated refresh token is presented again."""

from __future__ import annotations


class RefreshTokenReuseError(Exception):
    """Raised when a previously rotated refresh token is presented again.

    This usually indicates token theft. The service responds by revoking every
    session in the affected family.
    """
