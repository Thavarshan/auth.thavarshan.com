"""Refresh-token input."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class RefreshRequest(BaseModel):
    """Refresh-token input."""

    model_config = ConfigDict(extra="forbid")

    refresh_token: str = Field(min_length=16, max_length=512)
