"""Error type that is safe to expose through the HTTP API."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping


class ApiError(Exception):
    """An error that is safe to return to an API client.

    The centralized error handler uses these fields to build the stable error
    envelope without leaking internal exception details.
    """

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        """Create an API-safe error.

        Args:
            status_code: HTTP status code to send.
            code: Stable machine-readable error code.
            message: Human-readable message that is safe to expose.
            headers: Extra response headers (for example
                ``Retry-After`` on rate-limit responses).
        """
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.headers = dict(headers) if headers else {}
