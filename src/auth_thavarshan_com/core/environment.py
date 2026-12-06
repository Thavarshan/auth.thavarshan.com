"""Worker environment access."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast


def env_value(env: Any, name: str, default: str | None = None) -> str | None:
    """Read a string value from a Worker environment binding."""
    value: Any = getattr(env, name, None)
    if value is None and isinstance(env, Mapping):
        mapping = cast("Mapping[str, Any]", env)
        value = mapping.get(name)
    if value is None:
        return default
    if not isinstance(value, str):
        value = str(value)
    value = value.strip()
    return value or default
