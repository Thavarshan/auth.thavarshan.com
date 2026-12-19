"""Request model for revoking a single refresh session."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class LogoutRequest(BaseModel):
    """Logout input accepted by ``POST /v1/logout``.

    A refresh token identifies the session to revoke. The length bounds reject
        clearly malformed input before it reaches the repository.
    """

    model_config = ConfigDict(extra="forbid")

    refresh_token: str = Field(min_length=16, max_length=512)
