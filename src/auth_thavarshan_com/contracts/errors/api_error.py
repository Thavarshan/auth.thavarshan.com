"""Error type that is safe to expose through the HTTP API."""

from __future__ import annotations


class ApiError(Exception):
    """An error that is safe to return to an API client.

    The centralized error handler uses these fields to build the stable error
    envelope without leaking internal exception details.
    """

    def __init__(self, status_code: int, code: str, message: str) -> None:
        """Create an API-safe error.

        Args:
            status_code: HTTP status code to send.
            code: Stable machine-readable error code.
            message: Human-readable message that is safe to expose.
        """
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
