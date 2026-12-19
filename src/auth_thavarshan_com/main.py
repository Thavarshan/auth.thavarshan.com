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

try:
    from workers import asgi
except ModuleNotFoundError:
    Default: Any = None
else:

    class Default(asgi.entrypoint(app)):  # type: ignore[valid-type, misc]
        """ASGI entrypoint plus the cron handler for webhook delivery."""

        async def scheduled(self, event: Any) -> None:
            """Deliver due webhook outbox rows (see wrangler crons)."""
            from auth_thavarshan_com.api.providers import (
                run_webhook_delivery,
            )

            await run_webhook_delivery(getattr(self, "env", None))


__all__ = ["Default", "app"]
