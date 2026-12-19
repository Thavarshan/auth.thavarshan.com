"""Request model for partial self-service profile updates."""

from __future__ import annotations

from datetime import date  # noqa: TC003

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from auth_thavarshan_com.core.validation import (
    normalize_name,
    normalize_phone,
    normalize_username,
    validate_date_of_birth,
)


class UpdateProfileRequest(BaseModel):
    """Self-service profile update input for ``PATCH /v1/me``.

    Every field is optional so clients can send partial updates. The model-level
    validator rejects empty bodies and explicit ``null`` values for fields that
    cannot be cleared.
    """

    model_config = ConfigDict(extra="forbid")

    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    last_name: str | None = Field(default=None, min_length=1, max_length=100)
    username: str | None = Field(default=None, min_length=3, max_length=30)
    phone: str | None = Field(default=None, min_length=1, max_length=32)
    date_of_birth: date | None = None

    @field_validator("first_name", "last_name")
    @classmethod
    def _validate_name(cls, value: str | None) -> str | None:
        """Normalize a name when the field is present."""
        if value is None:
            return None

        return normalize_name(value)

    @field_validator("username")
    @classmethod
    def _validate_username(cls, value: str | None) -> str | None:
        """Normalize and validate a username when the field is present."""
        if value is None:
            return None

        return normalize_username(value)

    @field_validator("phone")
    @classmethod
    def _validate_phone(cls, value: str | None) -> str | None:
        """Normalize an international phone number when present."""
        if value is None:
            return None

        return normalize_phone(value)

    @field_validator("date_of_birth")
    @classmethod
    def _validate_date_of_birth(cls, value: date | None) -> date | None:
        """Validate the date when the field is present."""
        return validate_date_of_birth(value)

    @model_validator(mode="after")
    def _validate_patch(self) -> UpdateProfileRequest:
        """Require a non-empty patch with no null required fields."""
        if not self.model_fields_set:
            raise ValueError("At least one profile field must be provided")

        # ``date_of_birth`` may be cleared with null, but names, username,
        # and phone number are required profile fields and cannot be removed.
        for field in ("first_name", "last_name", "username", "phone"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} must not be null")

        return self
