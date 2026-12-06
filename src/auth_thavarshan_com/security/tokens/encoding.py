"""Base64url helpers for keys and JWKS."""

from __future__ import annotations

import base64


def b64url(data: bytes) -> str:
    """Encode bytes as unpadded base64url."""
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def decode_b64(value: str) -> bytes:
    """Decode padded or unpadded base64url."""
    padded = value + "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(padded)
