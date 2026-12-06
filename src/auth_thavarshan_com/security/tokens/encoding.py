"""Base64url encoders and decoders used by key and JWKS serialization.

JWKS values use the URL-safe alphabet without padding; configured keys accept
the padded or unpadded form.
"""

from __future__ import annotations

import base64


def b64url(data: bytes) -> str:
    """Encode bytes as unpadded base64url."""
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def decode_b64(value: str) -> bytes:
    """Decode a base64url value after restoring omitted padding."""
    padded = value + "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(padded)
