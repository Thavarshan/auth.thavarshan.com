"""Request model for consuming an email verification token."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class VerifyEmailRequest(BaseModel):
    """Email verification input for ``POST /v1/verify-email``.

    The raw token is sent once and hashed before lookup. Length bounds reject
    malformed payloads before they reach the repository.
    """

    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=16, max_length=512)
