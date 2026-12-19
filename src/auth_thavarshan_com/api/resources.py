"""Access Cloudflare bindings from the active request."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

from fastapi import Request  # noqa: TC002


def get_env(request: Request) -> Any:
    """Return the Cloudflare Worker environment for this request."""
    env = request.scope.get("env")
    if env is None:
        raise RuntimeError("Worker environment is unavailable")
    return env


def get_db(request: Request) -> Any:
    """Return the D1 binding from an object- or mapping-style environment."""
    env = get_env(request)
    db: Any = getattr(env, "DB", None)
    if db is None and isinstance(env, Mapping):
        db = cast("Mapping[str, Any]", env).get("DB")
    if db is None:
        raise RuntimeError("D1 binding DB is unavailable")
    return db
