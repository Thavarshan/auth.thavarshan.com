"""Worker and ASGI application entrypoint.

Wrangler bundles this directory as flat top-level modules, so the package alias
must be registered before the application is imported dynamically.
"""

from __future__ import annotations

import importlib
import sys
import types
from pathlib import Path
from typing import Any

if "auth_thavarshan_com" not in sys.modules:
    package = types.ModuleType("auth_thavarshan_com")
    package.__path__ = [str(Path(__file__).resolve().parent)]
    sys.modules["auth_thavarshan_com"] = package

app = importlib.import_module("auth_thavarshan_com.api.app").app
DATABASE_CLEANUP_CRON = "0 3 * * *"


async def dispatch_scheduled_event(controller: Any, env: Any) -> None:
    """Dispatch one Cron Trigger to its corresponding scheduled task."""
    from auth_thavarshan_com.api.providers import (
        run_database_cleanup,
        run_webhook_delivery,
    )

    if getattr(controller, "cron", None) == DATABASE_CLEANUP_CRON:
        await run_database_cleanup(env)
    else:
        await run_webhook_delivery(env)


try:
    from workers import asgi
except ModuleNotFoundError:
    Default: Any = None
else:

    class Default(asgi.entrypoint(app)):  # type: ignore[valid-type, misc]
        """ASGI entrypoint plus scheduled webhook and maintenance handlers."""

        env: Any

        async def scheduled(
            self, controller: Any, _env: Any, _ctx: Any
        ) -> None:
            """Dispatch webhook delivery and daily D1 retention cleanup."""
            await dispatch_scheduled_event(controller, self.env)


__all__ = ["Default", "app"]
