"""Request model for administrator updates to a user account."""

from __future__ import annotations

from typing import Self

from pydantic import model_validator

from auth_thavarshan_com.contracts.models.update_profile_request import (
    UpdateProfileRequest,
)


class AdminUpdateUserRequest(UpdateProfileRequest):
    """Admin profile fields, account activation, and admin promotion.

    Email, password, and roles remain outside this endpoint. Existing admins
    cannot be demoted.
    """

    is_active: bool | None = None
    is_admin: bool | None = None

    @model_validator(mode="after")
    def _validate_admin_flags(self) -> Self:
        """Reject null admin flags while allowing omitted fields."""
        for field in ("is_active", "is_admin"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} must not be null")
        return self
