"""Self-service profile update input."""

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
    validate_date_of_birth,
)


class UpdateProfileRequest(BaseModel):
    """Self-service profile update input."""

    model_config = ConfigDict(extra="forbid")

    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    last_name: str | None = Field(default=None, min_length=1, max_length=100)
    phone: str | None = Field(default=None, min_length=1, max_length=32)
    date_of_birth: date | None = None

    @field_validator("first_name", "last_name")
    @classmethod
    def _validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return normalize_name(value)

    @field_validator("phone")
    @classmethod
    def _validate_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return normalize_phone(value)

    @field_validator("date_of_birth")
    @classmethod
    def _validate_date_of_birth(cls, value: date | None) -> date | None:
        return validate_date_of_birth(value)

    @model_validator(mode="after")
    def _validate_patch(self) -> UpdateProfileRequest:
        if not self.model_fields_set:
            raise ValueError("At least one profile field must be provided")
        for field in ("first_name", "last_name", "phone"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} must not be null")
        return self
