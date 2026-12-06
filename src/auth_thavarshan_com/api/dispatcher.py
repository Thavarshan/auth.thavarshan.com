"""Register feature routers with the FastAPI application.

Route modules own endpoint definitions; this adapter keeps application setup
independent of the individual route declarations.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

    from fastapi import APIRouter, FastAPI


class RouteDispatcher:
    """Keep an ordered collection of routers for application registration."""

    def __init__(self, routers: Sequence[APIRouter]) -> None:
        self._routers = tuple(routers)

    def register(self, app: FastAPI) -> None:
        """Attach each configured router to ``app`` in declaration order."""
        for router in self._routers:
            app.include_router(router)
