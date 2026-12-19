"""Response model for the readiness endpoint."""

from __future__ import annotations

from pydantic import BaseModel


class ReadyResponse(BaseModel):
    """Readiness result returned by ``GET /ready``.

    ``status`` is ``"ready"`` only when every check passes.
    ``checks`` maps each dependency name to ``"ok"`` or ``"error"``.
    Uptime monitors can identify database outages or missing configuration.
    The payload does not reveal configuration values.
    """

    status: str
    checks: dict[str, str]
