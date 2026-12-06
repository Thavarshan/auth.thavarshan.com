"""Response model for a successful registration."""

from __future__ import annotations

from pydantic import BaseModel

from auth_thavarshan_com.contracts.models.user_response import UserResponse


class RegisterResponse(BaseModel):
    """Registration result returned by ``POST /v1/register``.

    The public profile is returned immediately, while the verification email
    is delivered asynchronously by the provider. ``email_verification_sent`` is
    ``False`` when development mode intentionally logs the link instead.
    """

    user: UserResponse
    email_verification_sent: bool
