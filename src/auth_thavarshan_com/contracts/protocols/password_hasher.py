"""Contract for remote password hashing and verification."""

from __future__ import annotations

from typing import Protocol


class PasswordHasher(Protocol):
    """Asynchronous password-hashing operations required by auth workflows."""

    async def hash_password(self, password: str) -> str:
        """Return a stored password hash."""
        ...

    async def verify_password(
        self, password: str, password_hash: str | None
    ) -> bool:
        """Check a password; ``None`` performs an unknown-account check."""
        ...

    async def check_health(self) -> bool:
        """Return whether the configured hashing service is reachable."""
        ...
