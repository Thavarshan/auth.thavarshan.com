"""API error payloads and exception handlers."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, cast

from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from auth_thavarshan_com.contracts.errors.api_error import ApiError

if TYPE_CHECKING:
    from fastapi import FastAPI, Request
    from starlette.types import HTTPExceptionHandler

logger = logging.getLogger(__name__)


def error_payload(
    code: str, message: str, fields: list[dict[str, str]] | None = None
) -> dict[str, Any]:
    """Build the stable error envelope."""
    error: dict[str, Any] = {"code": code, "message": message}
    if fields is not None:
        error["fields"] = fields
    return {"error": error}


async def api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
    """Render a safe, consistent API error."""
    return JSONResponse(
        status_code=exc.status_code,
        content=error_payload(exc.code, exc.message),
    )


async def validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Render sanitized request validation errors."""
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


async def unhandled_error_handler(
    request: Request, exc: Exception
) -> JSONResponse:
    """Render a generic error without leaking internals."""
    logger.error("Unhandled error: %s", type(exc).__name__)
    return JSONResponse(
        status_code=500,
        content=error_payload("internal_error", "Internal server error"),
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Register the application's exception handlers."""
    app.add_exception_handler(
        ApiError, cast("HTTPExceptionHandler", api_error_handler)
    )
    app.add_exception_handler(
        RequestValidationError,
        cast("HTTPExceptionHandler", validation_error_handler),
    )
    app.add_exception_handler(
        Exception, cast("HTTPExceptionHandler", unhandled_error_handler)
    )
