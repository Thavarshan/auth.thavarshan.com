"""Liveness route for checking whether the application can serve requests."""

from __future__ import annotations

from fastapi import APIRouter

from auth_thavarshan_com.contracts.models.health_response import HealthResponse

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Return a liveness response without querying external dependencies."""
    return HealthResponse(status="ok")
