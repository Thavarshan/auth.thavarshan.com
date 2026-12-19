"""Request model for inviting a user to set up their password."""

from __future__ import annotations

from datetime import date  # noqa: TC003

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from auth_thavarshan_com.core.validation import (
    normalize_name,
    normalize_phone,
    validate_date_of_birth,
)


class CreateInvitationRequest(BaseModel):
    """Input accepted by ``POST /v1/invitations``."""

    model_config = ConfigDict(extra="forbid")

    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    phone: str = Field(min_length=1, max_length=32)
    date_of_birth: date | None = None

    @field_validator("first_name", "last_name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        """Normalize and validate a first or last name."""
        return normalize_name(value)

    @field_validator("phone")
    @classmethod
    def _validate_phone(cls, value: str) -> str:
        """Normalize and validate an international phone number."""
        return normalize_phone(value)

    @field_validator("date_of_birth")
    @classmethod
    def _validate_date_of_birth(cls, value: date | None) -> date | None:
        """Reject implausible or future dates of birth."""
        return validate_date_of_birth(value)
