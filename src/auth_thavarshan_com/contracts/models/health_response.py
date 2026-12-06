"""Response model for the lightweight health endpoint."""

from __future__ import annotations

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Health check result returned by ``GET /health``.

    The payload is intentionally tiny so the endpoint can be used as a liveness
    probe without touching D1 or any other binding.
    """

    status: str
