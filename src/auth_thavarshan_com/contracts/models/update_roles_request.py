"""Request model for administrator-assigned user roles."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

from auth_thavarshan_com.core.validation import normalize_role


class UpdateRolesRequest(BaseModel):
    """Input for replacing a user's complete role list."""

    model_config = ConfigDict(extra="forbid")

    roles: list[str] = Field(max_length=50)

    @field_validator("roles")
    @classmethod
    def _validate_roles(cls, values: list[str]) -> list[str]:
        """Normalize role identifiers and reject duplicates."""
        normalized = [normalize_role(value) for value in values]
        if len(set(normalized)) != len(normalized):
            raise ValueError("Role names must be unique")
        return sorted(normalized)
