"""D1-backed user repository."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from auth_thavarshan_com.core.validation import normalize_email
from auth_thavarshan_com.db.d1 import execute, fetch_one

if TYPE_CHECKING:
    from collections.abc import Mapping

    from auth_thavarshan_com.contracts.protocols.database import Database

PUBLIC_USER_COLUMNS = (
    "id, first_name, last_name, email, phone, date_of_birth, is_active, "
    "is_admin, email_verified_at, phone_verified_at, last_login_at, "
    "created_at, updated_at"
)

UPDATEABLE_PROFILE_FIELDS = frozenset(
    {"first_name", "last_name", "phone", "date_of_birth"}
)


class D1UserRepository:
    """Persist users in Cloudflare D1."""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def find_by_email(self, email: str) -> Mapping[str, Any] | None:
        """Fetch a user by normalized email, including authentication fields."""
        return await fetch_one(
            self._db,
            "SELECT id, first_name, last_name, email, phone, password_hash, "
            "date_of_birth, is_active, is_admin, email_verified_at, "
            "phone_verified_at, last_login_at, created_at, updated_at "
            "FROM users WHERE email = ?",
            (normalize_email(email),),
        )

    async def get_public(self, user_id: str) -> Mapping[str, Any] | None:
        """Fetch the public profile of a user."""
        return await fetch_one(
            self._db,
            f"SELECT {PUBLIC_USER_COLUMNS} FROM users WHERE id = ?",  # noqa: S608
            (user_id,),
        )

    async def create(
        self,
        *,
        first_name: str,
        last_name: str,
        email: str,
        phone: str,
        password_hash: str,
        date_of_birth: str | None,
        now: str,
    ) -> str:
        """Insert a new user and return its identifier."""
        user_id = str(uuid.uuid4())
        await execute(
            self._db,
            "INSERT INTO users (id, first_name, last_name, email, phone, "
            "password_hash, date_of_birth, is_active, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)",
            (
                user_id,
                first_name,
                last_name,
                email,
                phone,
                password_hash,
                date_of_birth,
                now,
                now,
            ),
        )
        return user_id

    async def update_profile(
        self,
        user_id: str,
        updates: Mapping[str, str | None],
        *,
        now: str,
    ) -> Mapping[str, Any] | None:
        """Update mutable profile fields and return the public profile."""
        unknown = set(updates) - UPDATEABLE_PROFILE_FIELDS
        if unknown:
            raise ValueError("Unsupported profile field")
        if not updates:
            return await self.get_public(user_id)
        fields = sorted(updates)
        assignments = ", ".join(f"{field} = ?" for field in fields)
        params: list[str | None] = [updates[field] for field in fields]
        params.extend((now, user_id))
        await execute(
            self._db,
            f"UPDATE users SET {assignments}, updated_at = ? WHERE id = ?",  # noqa: S608
            params,
        )
        return await self.get_public(user_id)

    async def record_login(self, user_id: str, now: str) -> None:
        """Record a successful login timestamp."""
        await execute(
            self._db,
            "UPDATE users SET last_login_at = ?, updated_at = ? WHERE id = ?",
            (now, now, user_id),
        )

    async def delete(self, user_id: str) -> None:
        """Delete a user and cascading authentication records."""
        await execute(self._db, "DELETE FROM users WHERE id = ?", (user_id,))
