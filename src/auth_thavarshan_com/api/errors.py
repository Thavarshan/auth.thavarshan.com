"""Stable JSON error envelopes and centralized exception handling.

Known API and validation errors retain their public status and codes.
Unexpected exceptions are logged with request context and returned as generic
server errors.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, cast

from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from auth_thavarshan_com.contracts.errors.api_error import ApiError

if TYPE_CHECKING:
    from fastapi import FastAPI, Request
    from starlette.types import HTTPExceptionHandler


def error_payload(
    code: str, message: str, fields: list[dict[str, str]] | None = None
) -> dict[str, Any]:
    """Build the shared ``{"error": ...}`` response structure."""
    error: dict[str, Any] = {"code": code, "message": message}

    if fields is not None:
        error["fields"] = fields

    return {"error": error}


class ErrorHandler:
    """Register handlers that map exceptions to the public error contract."""

    def __init__(self, logger: logging.Logger | None = None) -> None:
        """Create the handler registry with an optional logger."""
        self._logger = logger or logging.getLogger(__name__)

    def register(self, app: FastAPI) -> None:
        """Attach handlers for domain, validation, and unexpected errors."""
        app.add_exception_handler(
            ApiError, cast("HTTPExceptionHandler", self.handle_api_error)
        )
        app.add_exception_handler(
            RequestValidationError,
            cast("HTTPExceptionHandler", self.handle_validation_error),
        )
        app.add_exception_handler(
            Exception, cast("HTTPExceptionHandler", self.handle_unhandled_error)
        )

    async def handle_api_error(
        self, _request: Request, exc: ApiError
    ) -> JSONResponse:
        """Preserve a domain error's status and public code and message."""
        return JSONResponse(
            status_code=exc.status_code,
            content=error_payload(exc.code, exc.message),
            headers=exc.headers or None,
        )

    async def handle_validation_error(
        self, _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        """Return at most twenty validation locations without input values."""
        fields: list[dict[str, str]] = []

        for error in exc.errors()[:20]:
            location = [
                str(part) for part in error.get("loc", ()) if part != "body"
            ]
            fields.append(
                {
                    "field": ".".join(location) or "body",
                    "message": str(error.get("msg", "Invalid value")),
                }
            )

        return JSONResponse(
            status_code=422,
            content=error_payload(
                "validation_error", "Request validation failed", fields
            ),
        )

    async def handle_unhandled_error(
        self, request: Request, exc: Exception
    ) -> JSONResponse:
        """Log request context and return a response that hides internals."""
        request_id = getattr(request.state, "request_id", "-")
        self._logger.error(
            "Unhandled API error: %s",
            type(exc).__name__,
            extra={
                "request_id": request_id,
                "event": "http.unhandled_error",
                "method": request.method,
                "path": request.url.path,
                "error_type": type(exc).__name__,
            },
            exc_info=exc,
        )
        return JSONResponse(
            status_code=500,
            content=error_payload("internal_error", "Internal server error"),
        )
