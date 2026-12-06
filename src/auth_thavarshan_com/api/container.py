"""Request-scoped service container."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable

    from fastapi import Request


class ServiceContainer:
    """Bind abstract services to request-aware factories."""

    def __init__(self) -> None:
        self._bindings: dict[Any, Callable[[Request], Any]] = {}

    def bind(self, abstract: Any, factory: Callable[[Request], Any]) -> None:
        """Register a factory for an abstract service."""
        self._bindings[abstract] = factory

    def resolve(self, abstract: Any, request: Request) -> Any:
        """Resolve a service for the current request."""
        factory = self._bindings.get(abstract)
        if factory is None:
            raise LookupError(f"No service registered for {abstract!r}")
        return factory(request)
