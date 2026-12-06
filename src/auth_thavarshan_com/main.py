"""Worker and ASGI application entrypoint."""

from __future__ import annotations

import sys
import types
from pathlib import Path
from typing import Any

if "auth_thavarshan_com" not in sys.modules:
    package = types.ModuleType("auth_thavarshan_com")
    package.__path__ = [str(Path(__file__).resolve().parent)]
    sys.modules["auth_thavarshan_com"] = package

from auth_thavarshan_com.api.app import app

try:
    from workers import asgi
except ModuleNotFoundError:
    Default: Any = None
else:
    Default = asgi.entrypoint(app)

__all__ = ["Default", "app"]
