"""Public user profile."""

from __future__ import annotations

from datetime import date  # noqa: TC003

from pydantic import BaseModel, EmailStr


class UserResponse(BaseModel):
    """Public user profile."""

    id: str
    first_name: str
    last_name: str
    email: EmailStr
    phone: str
    date_of_birth: date | None
    is_active: bool
    is_admin: bool
    email_verified_at: str | None
    phone_verified_at: str | None
    last_login_at: str | None
    created_at: str
    updated_at: str
