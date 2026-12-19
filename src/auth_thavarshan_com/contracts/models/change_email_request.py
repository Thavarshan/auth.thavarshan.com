"""Request model for initiating an authenticated email-address change."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class ChangeEmailRequest(BaseModel):
    """Input for ``POST /v1/me/email``."""

    model_config = ConfigDict(extra="forbid")

    new_email: EmailStr
    password: str = Field(min_length=1, max_length=128)
