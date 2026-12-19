"""D1 persistence adapter for user accounts and public profiles.

Authentication lookups include credential fields, while profile lookups use a
fixed public projection that excludes password hashes.
"""

from __future__ import annotations

import json
import uuid
from typing import TYPE_CHECKING, Any, cast

from auth_thavarshan_com.core.validation import normalize_email
from auth_thavarshan_com.db.d1 import execute, fetch_all, fetch_one

if TYPE_CHECKING:
    from collections.abc import Mapping

    from auth_thavarshan_com.contracts.protocols.database import Database

PUBLIC_USER_COLUMNS = (
    "id, first_name, last_name, username, email, phone, date_of_birth, "
    "is_active, is_admin, roles, token_version, email_verified_at, "
    "phone_verified_at, last_login_at, created_at, updated_at"
)

UPDATEABLE_PROFILE_FIELDS = frozenset(
    {"first_name", "last_name", "username", "phone", "date_of_birth"}
)
UPDATEABLE_ADMIN_FIELDS = UPDATEABLE_PROFILE_FIELDS | {"is_active", "is_admin"}


class D1UserRepository:
    """Implement user persistence and profile queries using Cloudflare D1."""

    def __init__(self, db: Database) -> None:
        """Store the D1 binding used by this repository."""
        self._db = db

    async def find_by_email(self, email: str) -> Mapping[str, Any] | None:
        """Fetch a normalized-email match, including its password hash."""
        user = await fetch_one(
            self._db,
            "SELECT id, first_name, last_name, username, email, phone, "
            "password_hash, date_of_birth, is_active, is_admin, roles, "
            "token_version, "
            "email_verified_at, "
            "phone_verified_at, last_login_at, created_at, updated_at "
            "FROM users WHERE email = ?",
            (normalize_email(email),),
        )
        return self._decode_roles(user)

    async def get_auth_by_id(self, user_id: str) -> Mapping[str, Any] | None:
        """Fetch only credential and account-state fields for a user ID."""
        return await fetch_one(
            self._db,
            "SELECT id, email, password_hash, is_active "
            "FROM users WHERE id = ?",
            (user_id,),
        )

    async def find_by_username(self, username: str) -> Mapping[str, Any] | None:
        """Fetch a user by username; callers only need its identifier."""
        return await fetch_one(
            self._db,
            "SELECT id, username FROM users WHERE username = ?",
            (username,),
        )

    async def get_public(self, user_id: str) -> Mapping[str, Any] | None:
        """Fetch only the fields safe for public profile responses."""
        user = await fetch_one(
            self._db,
            f"SELECT {PUBLIC_USER_COLUMNS} "  # noqa: S608
            "FROM users WHERE id = ?",
            (user_id,),
        )
        return self._decode_roles(user)

    async def list_public(
        self,
        *,
        limit: int,
        after_id: str | None = None,
        email: str | None = None,
    ) -> list[Mapping[str, Any]]:
        """List profiles by ID with optional exact email filtering."""
        clauses: list[str] = []
        params: list[Any] = []
        if email is not None:
            clauses.append("email = ?")
            params.append(normalize_email(email))
        if after_id is not None:
            clauses.append("id > ?")
            params.append(after_id)

        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        rows = await fetch_all(
            self._db,
            f"SELECT {PUBLIC_USER_COLUMNS} FROM users{where} "  # noqa: S608
            "ORDER BY id ASC LIMIT ?",
            params,
        )
        return [
            decoded
            for row in rows
            if (decoded := self._decode_roles(row)) is not None
        ]

    @staticmethod
    def _decode_roles(
        user: dict[str, Any] | None,
    ) -> dict[str, Any] | None:
        """Convert the persisted JSON array into the public roles list."""
        if user is None:
            return None
        decoded = dict(user)
        roles = json.loads(str(decoded.get("roles", "[]")))
        role_values = (
            cast("list[Any]", roles) if isinstance(roles, list) else []
        )
        if not isinstance(roles, list) or not all(
            isinstance(role, str) for role in role_values
        ):
            raise ValueError("Stored user roles are malformed")
        decoded["roles"] = cast("list[str]", roles)
        return decoded

    async def create(
        self,
        *,
        first_name: str,
        last_name: str,
        username: str,
        email: str,
        phone: str,
        password_hash: str,
        date_of_birth: str | None,
        now: str,
    ) -> str:
        """Insert an active user and return its generated UUID."""
        user_id = str(uuid.uuid4())
        await execute(
            self._db,
            "INSERT INTO users (id, first_name, last_name, username, email, "
            "phone, password_hash, date_of_birth, is_active, created_at, "
            "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)",
            (
                user_id,
                first_name,
                last_name,
                username,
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
        """Update allowlisted fields and return the resulting public profile.

        Unknown fields fail closed; an empty update simply returns the current
        profile without issuing an UPDATE statement.
        """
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
            f"UPDATE users SET {assignments}, "  # noqa: S608
            "updated_at = ? WHERE id = ?",
            params,
        )
        return await self.get_public(user_id)

    async def update_admin_user(
        self,
        user_id: str,
        updates: Mapping[str, str | bool | None],
        *,
        now: str,
    ) -> Mapping[str, Any] | None:
        """Apply admin-allowlisted fields; database triggers protect admins."""
        unknown = set(updates) - UPDATEABLE_ADMIN_FIELDS
        if unknown:
            raise ValueError("Unsupported admin user field")
        if not updates:
            return await self.get_public(user_id)

        fields = sorted(updates)
        assignments = ", ".join(f"{field} = ?" for field in fields)
        params: list[Any] = [
            int(value)
            if field in {"is_active", "is_admin"} and value is not None
            else value
            for field in fields
            for value in (updates[field],)
        ]
        params.extend((now, user_id))
        await execute(
            self._db,
            f"UPDATE users SET {assignments}, "  # noqa: S608
            "updated_at = ? WHERE id = ?",
            params,
        )
        return await self.get_public(user_id)

    async def update_roles(
        self, user_id: str, roles: list[str], *, now: str
    ) -> Mapping[str, Any] | None:
        """Replace roles and bump the token version to invalidate old JWTs."""
        await execute(
            self._db,
            "UPDATE users SET roles = ?, token_version = token_version + 1, "
            "updated_at = ? WHERE id = ?",
            (json.dumps(roles, separators=(",", ":")), now, user_id),
        )
        return await self.get_public(user_id)

    async def bump_token_version(self, user_id: str, now: str) -> int:
        """Increment token_version, invalidating outstanding access tokens."""
        row = await fetch_one(
            self._db,
            "UPDATE users SET token_version = token_version + 1,"
            " updated_at = ? WHERE id = ? RETURNING token_version",
            (now, user_id),
        )
        return int(row["token_version"]) if row is not None else 0

    async def update_password_hash(
        self, user_id: str, password_hash: str, *, now: str
    ) -> None:
        """Replace a user's password hash and update its modification time."""
        await execute(
            self._db,
            "UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?",
            (password_hash, now, user_id),
        )

    async def record_login(self, user_id: str, now: str) -> None:
        """Set the last-login and updated timestamps after authentication."""
        await execute(
            self._db,
            "UPDATE users SET last_login_at = ?, updated_at = ? WHERE id = ?",
            (now, now, user_id),
        )

    async def delete(self, user_id: str) -> None:
        """Delete a user; database constraints handle dependent records."""
        await execute(self._db, "DELETE FROM users WHERE id = ?", (user_id,))
