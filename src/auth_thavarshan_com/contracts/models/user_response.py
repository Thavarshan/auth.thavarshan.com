"""Public representation of a user account."""

from __future__ import annotations

from datetime import date  # noqa: TC003

from pydantic import BaseModel, EmailStr


class UserResponse(BaseModel):
    """Public user profile returned by the API.

    The model intentionally excludes password hashes and internal verification
    state. Timestamps are stored and returned as UTC ISO 8601 strings.
    """

    # Identity
    id: str
    first_name: str
    last_name: str
    username: str

    # Contact details
    email: EmailStr
    phone: str
    date_of_birth: date | None

    # Account state
    is_active: bool
    is_admin: bool
    roles: list[str]
    email_verified_at: str | None
    phone_verified_at: str | None
    last_login_at: str | None

    # Audit timestamps
    created_at: str
    updated_at: str
