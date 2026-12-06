"""Request model for rotating a refresh token."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class RefreshRequest(BaseModel):
    """Refresh input accepted by ``POST /v1/refresh``.

    The opaque token is rotated on every successful use, so clients must store
    the replacement returned in the response.
    """

    model_config = ConfigDict(extra="forbid")

    refresh_token: str = Field(min_length=16, max_length=512)
