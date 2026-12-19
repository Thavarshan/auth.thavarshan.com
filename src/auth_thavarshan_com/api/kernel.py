"""Application bootstrap and request lifecycle middleware.

The kernel configures FastAPI, exposes the service container to requests, and
adds request identifiers and structured access logging.
"""

from __future__ import annotations

import logging
import time
import uuid
from typing import TYPE_CHECKING

from fastapi import FastAPI

from auth_thavarshan_com.api.middleware import security_middleware
from auth_thavarshan_com.core.observability import (
    clear_request_id,
    set_request_id,
)

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from fastapi import Request, Response

    from auth_thavarshan_com.api.container import ServiceContainer
    from auth_thavarshan_com.api.dispatcher import RouteDispatcher
    from auth_thavarshan_com.api.errors import ErrorHandler


class HttpKernel:
    """Configure the ASGI app and wrap requests with common lifecycle behavior.

    Routes and exception translation are provided by dedicated adapters so the
    kernel remains responsible for application-wide setup and request context.
    """

    def __init__(
        self,
        *,
        container: ServiceContainer,
        dispatcher: RouteDispatcher,
        error_handler: ErrorHandler,
        title: str,
        version: str,
        logger: logging.Logger | None = None,
    ) -> None:
        self._container = container
        self._dispatcher = dispatcher
        self._error_handler = error_handler
        self._title = title
        self._version = version
        self._logger = logger or logging.getLogger("auth_thavarshan_com.http")

    def boot(self) -> FastAPI:
        """Create FastAPI and register middleware, errors, and routes."""
        app = FastAPI(
            title=self._title,
            version=self._version,
            docs_url=None,
            redoc_url=None,
            openapi_url=None,
        )
        app.state.container = self._container
        app.state.kernel = self
        app.middleware("http")(security_middleware)
        app.middleware("http")(self.handle)
        self._error_handler.register(app)
        self._dispatcher.register(app)

        return app

    async def handle(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        """Attach request context, log the outcome, and return the response.

        Failures are logged and re-raised so the registered exception handlers
        can translate them into the public error format.
        """
        request_id = uuid.uuid4().hex
        request.state.request_id = request_id
        request.scope["container"] = self._container
        set_request_id(request_id)
        started = time.perf_counter()

        try:
            response = await call_next(request)
            elapsed_ms = (time.perf_counter() - started) * 1000
            self._logger.info(
                "%s %s %s %.1fms",
                request.method,
                request.url.path,
                response.status_code,
                elapsed_ms,
                extra={
                    "request_id": request_id,
                    "event": "http.request",
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "duration_ms": round(elapsed_ms, 1),
                },
            )
            response.headers["X-Request-ID"] = request_id
            return response
        except Exception as exc:
            self._logger.exception(
                "HTTP request failed: %s %s",
                request.method,
                request.url.path,
                extra={
                    "request_id": request_id,
                    "event": "http.request_failed",
                    "method": request.method,
                    "path": request.url.path,
                    "error_type": type(exc).__name__,
                },
            )
            raise
        finally:
            clear_request_id()
