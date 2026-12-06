"""Opaque token generation and hashing."""

from __future__ import annotations

import hashlib
import secrets


def generate_refresh_token() -> str:
    """Generate a high-entropy opaque refresh token."""
    return secrets.token_urlsafe(48)


def generate_verification_token() -> str:
    """Generate a high-entropy email verification token."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Hash an opaque token for storage using SHA-256."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
