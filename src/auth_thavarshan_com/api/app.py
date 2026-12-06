"""FastAPI application factory."""

from __future__ import annotations

from fastapi import FastAPI

from auth_thavarshan_com.api.errors import register_exception_handlers
from auth_thavarshan_com.api.middleware import security_middleware
from auth_thavarshan_com.api.routes import auth, health, jwks, profile


def create_app() -> FastAPI:
    """Build the ASGI application."""
    app = FastAPI(
        title="auth.thavarshan.com",
        version="1.1.1",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.middleware("http")(security_middleware)
    register_exception_handlers(app)
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(profile.router)
    app.include_router(jwks.router)
    return app


app = create_app()
