"""Factory registry for services resolved against the current request.

Bindings accept the active request so adapters can obtain Worker environment
and database resources only when a service is needed.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable

    from fastapi import Request


class ServiceContainer:
    """Bind service abstractions to request-aware factories.

    The container deliberately does not cache resolved instances; each
    resolution invokes its registered factory with the active request.
    """

    def __init__(self) -> None:
        self._bindings: dict[Any, Callable[[Request], Any]] = {}

    def bind(self, abstract: Any, factory: Callable[[Request], Any]) -> None:
        """Associate an abstraction with the factory that builds its service."""
        self._bindings[abstract] = factory

    def resolve(self, abstract: Any, request: Request) -> Any:
        """Build a service for ``request`` or raise when it is unregistered."""
        factory = self._bindings.get(abstract)
        if factory is None:
            raise LookupError(f"No service registered for {abstract!r}")
        return factory(request)
