"""Response model for the lightweight health endpoint."""

from __future__ import annotations

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Health check result returned by ``GET /health``.

    The small payload lets uptime monitors check liveness without accessing
    D1 or any other binding.
    """

    status: str
