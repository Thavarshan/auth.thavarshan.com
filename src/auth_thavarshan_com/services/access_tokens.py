"""Access-token application service."""

from __future__ import annotations

from typing import Any

from auth_thavarshan_com.security.tokens.access import (
    sign_access_token,
    verify_access_token,
)
from auth_thavarshan_com.security.tokens.jwks import build_jwks


class AccessTokenService:
    """Issue and verify access tokens for the current environment."""

    def __init__(self, env: Any) -> None:
        self._env = env

    def sign(self, user_id: str) -> tuple[str, int]:
        """Create an access token for a user."""
        return sign_access_token(self._env, user_id)

    def verify(self, token: str) -> dict[str, Any]:
        """Verify an access token and return its claims."""
        return verify_access_token(self._env, token)

    def jwks(self) -> dict[str, Any]:
        """Return the public JSON Web Key Set."""
        return build_jwks(self._env)
