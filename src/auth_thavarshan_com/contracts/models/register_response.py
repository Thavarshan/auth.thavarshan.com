"""Registration result."""

from __future__ import annotations

from pydantic import BaseModel

from auth_thavarshan_com.contracts.models.user_response import UserResponse


class RegisterResponse(BaseModel):
    """Registration result."""

    user: UserResponse
    email_verification_sent: bool
