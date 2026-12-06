"""Health endpoint."""

from __future__ import annotations

from fastapi import APIRouter

from auth_thavarshan_com.contracts.models.health_response import HealthResponse

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Return a lightweight liveness response."""
    return HealthResponse(status="ok")
