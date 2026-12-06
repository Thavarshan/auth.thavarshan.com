"""Helpers for reading Cloudflare Worker environment bindings.

Worker bindings normally arrive as object attributes, but tests and local
adapters may expose them as mappings. The helpers in this module hide that
difference and apply the small amount of normalization the application needs.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast


def env_value(env: Any, name: str, default: str | None = None) -> str | None:
    """Read a string value from a Worker environment binding.

    Cloudflare exposes bindings as attributes on the ``env`` object, while
    tests commonly use dictionaries. This helper supports both shapes and
    treats blank strings as missing values.

    Args:
        env: Worker environment object or mapping.
        name: Binding name to read.
        default: Value returned when the binding is missing or blank.

    Returns:
        The trimmed binding value, or ``default`` when nothing usable exists.
    """
    value: Any = getattr(env, name, None)

    # Fall back to mapping-style access for tests and local adapters.
    if value is None and isinstance(env, Mapping):
        mapping = cast("Mapping[str, Any]", env)
        value = mapping.get(name)

    if value is None:
        return default

    # Bindings are expected to be strings, but local tooling may provide
    # numbers or booleans. Coercing keeps the public contract predictable.
    if not isinstance(value, str):
        value = str(value)

    value = value.strip()
    return value or default
