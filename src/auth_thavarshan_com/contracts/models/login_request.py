"""Request model for email and password login."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class LoginRequest(BaseModel):
    """Login input accepted by ``POST /v1/login``.

    Unknown fields are rejected so clients notice typos instead of silently
    sending unused data.
    """

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
