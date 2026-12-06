"""Email verification input."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class VerifyEmailRequest(BaseModel):
    """Email verification input."""

    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=16, max_length=512)
