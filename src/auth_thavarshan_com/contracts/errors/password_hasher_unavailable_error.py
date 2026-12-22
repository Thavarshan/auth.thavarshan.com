"""Error raised when the remote password hasher cannot serve a request."""

from __future__ import annotations

from auth_thavarshan_com.contracts.errors.api_error import ApiError


class PasswordHasherUnavailableError(ApiError):
    """Represent a fail-closed password-hasher dependency failure."""

    def __init__(self) -> None:
        """Create a safe service-unavailable response."""
        super().__init__(
            503,
            "password_service_unavailable",
            "Password service is temporarily unavailable",
            headers={"Retry-After": "1"},
        )
