"""Algorithm and lifetime settings shared by token operations."""

from __future__ import annotations

from datetime import timedelta

ALGORITHM = "EdDSA"
DEFAULT_ISSUER = "https://auth.thavarshan.com"
DEFAULT_AUDIENCE = "auth.thavarshan.com"
ACCESS_TOKEN_TTL = timedelta(minutes=15)
REFRESH_TOKEN_TTL = timedelta(days=30)
VERIFICATION_TOKEN_TTL = timedelta(hours=24)
ACCESS_TOKEN_SECONDS = int(ACCESS_TOKEN_TTL.total_seconds())
REFRESH_TOKEN_SECONDS = int(REFRESH_TOKEN_TTL.total_seconds())
VERIFICATION_TOKEN_SECONDS = int(VERIFICATION_TOKEN_TTL.total_seconds())
