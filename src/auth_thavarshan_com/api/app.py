"""Construct the ASGI application from the API's framework adapters.

The factory wires route modules, service providers, middleware, and exception
handling while keeping application startup in one place.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from auth_thavarshan_com import __version__
from auth_thavarshan_com.api.errors import ErrorHandler
from auth_thavarshan_com.api.kernel import HttpKernel
from auth_thavarshan_com.api.routes import auth, health, jwks, profile, users

if TYPE_CHECKING:
    from fastapi import FastAPI


def create_app() -> FastAPI:
    """Build and configure the service's FastAPI application."""
    kernel = HttpKernel(
        routers=(
            health.router,
            auth.router,
            profile.router,
            users.router,
            jwks.router,
        ),
        error_handler=ErrorHandler(),
        title="auth.thavarshan.com",
        version=__version__,
    )
    return kernel.boot()


app = create_app()
