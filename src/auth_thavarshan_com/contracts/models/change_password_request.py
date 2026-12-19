"""Request model for changing the authenticated user's password."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

from auth_thavarshan_com.core.passwords import validate_password_strength


class ChangePasswordRequest(BaseModel):
    """Input for ``POST /v1/me/password``."""

    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=1, max_length=128)

    @field_validator("new_password")
    @classmethod
    def _validate_new_password(cls, value: str) -> str:
        """Apply the same strength policy used during registration."""
        return validate_password_strength(value)
