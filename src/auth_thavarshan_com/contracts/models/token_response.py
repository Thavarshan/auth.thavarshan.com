"""Response model for issued access and refresh tokens."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class TokenResponse(BaseModel):
    """Issued access and refresh tokens.

    Access tokens are short-lived JWTs. Refresh tokens are opaque, single-use,
    and rotated on every successful refresh.
    """

    access_token: str
    refresh_token: str
    token_type: Literal["Bearer"] = "Bearer"  # noqa: S105
    expires_in: int
