"""Request model for completing an invitation password setup."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

from auth_thavarshan_com.core.passwords import validate_password_strength


class PasswordSetupRequest(BaseModel):
    """Input accepted by ``POST /v1/password/setup``."""

    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=1, max_length=256)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("password")
    @classmethod
    def _validate_password(cls, value: str) -> str:
        """Apply the same password policy used during registration."""
        return validate_password_strength(value)
