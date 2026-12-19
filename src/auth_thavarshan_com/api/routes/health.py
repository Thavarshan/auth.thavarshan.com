"""Liveness and readiness routes.

``GET /health`` is a pure liveness probe that never touches a binding.
``GET /ready`` additionally verifies the dependencies a request needs:
it runs a trivial query against D1 and, in production, confirms that
email delivery is configured. Either failure returns ``503``.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from auth_thavarshan_com.contracts.models.health_response import HealthResponse
from auth_thavarshan_com.contracts.models.ready_response import ReadyResponse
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
async def ready(request: Request) -> JSONResponse:
    """Return readiness after checking D1 and production email configuration."""
    checks: dict[str, str] = {"database": "ok", "email": "ok"}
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
