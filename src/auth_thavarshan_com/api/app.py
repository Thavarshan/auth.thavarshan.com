"""Construct the ASGI application from the API's framework adapters.

The factory wires route modules, service providers, middleware, and exception
handling while keeping application startup in one place.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from auth_thavarshan_com.api.container import ServiceContainer
from auth_thavarshan_com.api.dispatcher import RouteDispatcher
from auth_thavarshan_com.api.errors import ErrorHandler
from auth_thavarshan_com.api.kernel import HttpKernel
from auth_thavarshan_com.api.providers import register_services
from auth_thavarshan_com.api.routes import auth, health, jwks, profile

if TYPE_CHECKING:
    from fastapi import FastAPI


def create_app() -> FastAPI:
    """Build and configure the service's FastAPI application."""
    container = ServiceContainer()
    register_services(container)

    kernel = HttpKernel(
        container=container,
        dispatcher=RouteDispatcher(
            (health.router, auth.router, profile.router, jwks.router)
        ),
        error_handler=ErrorHandler(),
        title="auth.thavarshan.com",
        version="1.1.1",
    )
    return kernel.boot()


app = create_app()
