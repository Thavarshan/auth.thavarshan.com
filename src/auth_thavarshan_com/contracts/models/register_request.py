"""Request model for creating a new account."""

from __future__ import annotations

from datetime import date  # noqa: TC003

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from auth_thavarshan_com.core.passwords import validate_password_strength
from auth_thavarshan_com.core.validation import (
    normalize_name,
    normalize_phone,
    validate_date_of_birth,
)


class RegisterRequest(BaseModel):
    """Registration input accepted by ``POST /v1/register``.

    Field validators normalize names and phone numbers and enforce the same
    password policy used outside the HTTP layer. Email normalization happens
    in the route so the original input remains available to the model.
    """

    model_config = ConfigDict(extra="forbid")

    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    phone: str = Field(min_length=1, max_length=32)
    password: str = Field(min_length=1, max_length=128)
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

    @field_validator("password")
    @classmethod
    def _validate_password(cls, value: str) -> str:
        """Apply the central password-strength policy."""
        return validate_password_strength(value)

    @field_validator("date_of_birth")
    @classmethod
    def _validate_date_of_birth(cls, value: date | None) -> date | None:
        """Reject implausible or future dates of birth."""
        return validate_date_of_birth(value)
