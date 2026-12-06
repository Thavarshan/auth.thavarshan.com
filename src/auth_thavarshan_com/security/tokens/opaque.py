"""High-entropy refresh and verification token primitives.

Raw tokens are designed for client transport; callers should persist only the
one-way SHA-256 digest returned by ``hash_token``.
"""

from __future__ import annotations

import hashlib
import secrets


def generate_refresh_token() -> str:
    """Generate a URL-safe refresh token using cryptographic randomness."""
    return secrets.token_urlsafe(48)


def generate_verification_token() -> str:
    """Generate a URL-safe, cryptographically random verification token."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Return the lowercase SHA-256 digest used for token persistence."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
