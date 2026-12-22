"""Liveness and readiness routes.

``GET /health`` checks liveness without accessing a binding.
``GET /ready`` checks D1, Argonaut, and production email configuration.
Either check returns ``503`` when it fails.
"""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from auth_thavarshan_com.api.providers import get_password_hasher
from auth_thavarshan_com.contracts.models.health_response import HealthResponse
from auth_thavarshan_com.contracts.models.ready_response import ReadyResponse
from auth_thavarshan_com.contracts.protocols.password_hasher import (
    PasswordHasher,
)
from auth_thavarshan_com.core.environment import env_value
from auth_thavarshan_com.core.observability import log_event
from auth_thavarshan_com.db.d1 import fetch_one
from auth_thavarshan_com.services.email_delivery import is_development

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Return a liveness response without querying external dependencies."""
    return HealthResponse(status="ok")


@router.get("/ready", response_model=ReadyResponse)
async def ready(
    request: Request,
    password_hasher: Annotated[PasswordHasher, Depends(get_password_hasher)],
) -> JSONResponse:
    """Check D1, Argonaut, and production email before reporting readiness."""
    checks: dict[str, str] = {
        "database": "ok",
        "email": "ok",
        "password_hasher": "ok",
    }
    env = request.scope.get("env")

    try:
        db = getattr(env, "DB", None)
        if db is None:
            raise RuntimeError("D1 binding DB is unavailable")
        row = await fetch_one(db, "SELECT 1 AS ok")
        if row is None or int(row.get("ok", 0)) != 1:
            raise RuntimeError("D1 readiness query returned no result")
    except Exception as exc:
        checks["database"] = "error"
        log_event(
            logger,
            "readiness.check_failed",
            level=logging.WARNING,
            fields={
                "check": "database",
                "error_type": type(exc).__name__,
            },
        )

    try:
        if not await password_hasher.check_health():
            raise RuntimeError("Argonaut health check failed")
    except Exception as exc:
        checks["password_hasher"] = "error"  # noqa: S105
        log_event(
            logger,
            "readiness.check_failed",
            level=logging.WARNING,
            fields={
                "check": "password_hasher",
                "error_type": type(exc).__name__,
            },
        )

    if not is_development(env) and (
        not env_value(env, "RESEND_API_KEY") or not env_value(env, "EMAIL_FROM")
    ):
        checks["email"] = "error"
        log_event(
            logger,
            "readiness.check_failed",
            level=logging.WARNING,
            fields={"check": "email", "error_type": "not_configured"},
        )

    is_ready = all(value == "ok" for value in checks.values())
    body = ReadyResponse(
        status="ready" if is_ready else "not_ready",
        checks=checks,
    )
    return JSONResponse(
        status_code=200 if body.status == "ready" else 503,
        content=body.model_dump(),
    )
