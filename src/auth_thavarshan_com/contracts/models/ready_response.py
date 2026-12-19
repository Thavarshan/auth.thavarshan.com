"""Response model for the readiness endpoint."""

from __future__ import annotations

from pydantic import BaseModel


class ReadyResponse(BaseModel):
    """Readiness result returned by ``GET /ready``.

    ``status`` is ``"ready"`` only when every check passed. ``checks``
    maps each dependency name to ``"ok"`` or ``"error"`` so uptime
    monitors can tell a database outage from missing configuration
    without the payload leaking any configuration values.
    """

    status: str
    checks: dict[str, str]
