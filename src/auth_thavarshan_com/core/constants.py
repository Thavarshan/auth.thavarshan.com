"""Shared, low-level constants used across the service.

These values are dependency-free so that any layer can import them without
risking a circular import. Keeping them here also avoids scattering magic
numbers through the HTTP and security layers.
"""

from __future__ import annotations

# Largest request body accepted by the HTTP middleware, in bytes.
MAX_CONTENT_LENGTH = 16_384
