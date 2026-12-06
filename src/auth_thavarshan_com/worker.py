"""Cloudflare Python Worker entrypoint.

Wrangler bundles Python modules from the entrypoint's directory as flat
top-level modules. Registering a package alias keeps the package imports in
the rest of the application working on both Workers and CPython.
"""

import sys
import types
from pathlib import Path

if "auth_thavarshan_com" not in sys.modules:
    package = types.ModuleType("auth_thavarshan_com")
    package.__path__ = [str(Path(__file__).resolve().parent)]
    sys.modules["auth_thavarshan_com"] = package

from workers import asgi

from auth_thavarshan_com.main import app

Default = asgi.entrypoint(app)
