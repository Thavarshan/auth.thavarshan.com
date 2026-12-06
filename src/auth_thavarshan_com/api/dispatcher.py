"""Route registration and dispatch."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

    from fastapi import APIRouter, FastAPI


class RouteDispatcher:
    """Register route modules on the application."""

    def __init__(self, routers: Sequence[APIRouter]) -> None:
        self._routers = tuple(routers)

    def register(self, app: FastAPI) -> None:
        """Include every configured router in the application."""
        for router in self._routers:
            app.include_router(router)
