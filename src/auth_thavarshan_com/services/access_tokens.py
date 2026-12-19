"""Application-facing operations for access tokens and JWKS.

Cryptographic signing and verification are implemented by security primitives;
this service adapts those operations to the Worker environment.
"""

from __future__ import annotations

from typing import Any

from auth_thavarshan_com.security.tokens.access import (
    sign_access_token,
    verify_access_token,
)
from auth_thavarshan_com.security.tokens.jwks import build_jwks


class AccessTokenService:
    """Issue and verify access tokens for the current environment.

    The environment supplies signing keys, issuer, audience, and optional key
    rotation configuration.
    """

    def __init__(self, env: Any) -> None:
        self._env = env

    def sign(self, user_id: str, token_version: int = 0) -> tuple[str, int]:
        """Return a signed access token and its lifetime in seconds."""
        return sign_access_token(self._env, user_id, token_version)

    def verify(self, token: str) -> dict[str, Any]:
        """Verify a token and return its validated claims."""
        return verify_access_token(self._env, token)

    def jwks(self) -> dict[str, Any]:
        """Return public keys suitable for external token verification."""
        return build_jwks(self._env)
