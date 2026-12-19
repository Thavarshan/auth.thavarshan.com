"""Request body limits, CORS, and baseline response security headers.

The middleware applies CORS only to explicitly configured origins and rejects
oversized request bodies before route handlers process them.
"""

from __future__ import annotations

from typing import Any

from fastapi import Request, Response
from fastapi.responses import JSONResponse

from auth_thavarshan_com.api.errors import error_payload
from auth_thavarshan_com.core.constants import MAX_CONTENT_LENGTH
from auth_thavarshan_com.core.environment import env_value


def cors_origins(env: Any) -> set[str]:
    """Parse the comma-separated allowlist from the Worker environment."""
    raw = env_value(env, "CORS_ALLOW_ORIGINS", "") or ""
    return {item.strip() for item in raw.split(",") if item.strip()}


def apply_cors(response: Response, origin: str) -> None:
    """Set the CORS policy headers for a previously approved origin."""
    headers = response.headers
    headers["Access-Control-Allow-Origin"] = origin
    headers["Vary"] = "Origin"
    headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type"
    headers["Access-Control-Allow-Methods"] = (
        "GET, POST, PUT, PATCH, DELETE, OPTIONS"
    )
    headers["Access-Control-Max-Age"] = "600"


def apply_security_headers(response: Response) -> None:
    """Set baseline browser protections without overriding cache policy."""
    headers = response.headers
    if "cache-control" not in headers:
        headers["Cache-Control"] = "no-store"
    headers["X-Content-Type-Options"] = "nosniff"
    headers["X-Frame-Options"] = "DENY"
    headers["Referrer-Policy"] = "no-referrer"
    headers["Content-Security-Policy"] = (
        "default-src 'none'; frame-ancestors 'none'"
    )
    headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"


def _payload_too_large() -> JSONResponse:
    """Build the standard 413 response and apply baseline security headers."""
    response = JSONResponse(
        status_code=413,
        content=error_payload("payload_too_large", "Request body is too large"),
    )
    apply_security_headers(response)
    return response


async def security_middleware(request: Request, call_next: Any) -> Response:
    """Enforce body limits and apply CORS and response security headers.

    Bodies are buffered only for methods that can carry a request payload so
    downstream handlers can read the validated bytes.
    """
    content_length = request.headers.get("content-length")

    if content_length is not None:
        try:
            too_large = int(content_length) > MAX_CONTENT_LENGTH
        except ValueError:
            too_large = True
        if too_large:
            return _payload_too_large()

    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > MAX_CONTENT_LENGTH:
                return _payload_too_large()
        # Starlette caches the body here so downstream handlers can read it.
        request._body = bytes(body)  # type: ignore[attr-defined]

    env = request.scope.get("env")
    origin = request.headers.get("origin")
    allowed = cors_origins(env)
    if request.method == "OPTIONS":
        response = Response(status_code=204)
        if origin and origin in allowed:
            apply_cors(response, origin)
        apply_security_headers(response)
        return response

    response = await call_next(request)
    if origin and origin in allowed:
        apply_cors(response, origin)
    apply_security_headers(response)
    return response
