"""Request model for confirming a pending email-address change."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class ConfirmEmailChangeRequest(BaseModel):
    """Input for ``POST /v1/me/email/confirm``."""

    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=16, max_length=512)
