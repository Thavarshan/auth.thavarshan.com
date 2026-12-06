"""User validation, normalization, and direct D1 queries."""

from __future__ import annotations

import re
import uuid
from datetime import date
from typing import TYPE_CHECKING, Any

from auth_thavarshan_com.database import execute, fetch_one

if TYPE_CHECKING:
    from collections.abc import Mapping

PUBLIC_USER_COLUMNS = (
    "id, first_name, last_name, email, phone, date_of_birth, is_active, "
    "is_admin, email_verified_at, phone_verified_at, last_login_at, "
    "created_at, updated_at"
)

UPDATEABLE_PROFILE_FIELDS = frozenset(
    {"first_name", "last_name", "phone", "date_of_birth"}
)

_PHONE_PATTERN = re.compile(r"^\+?[0-9 ()\-\.]+$")


def normalize_email(email: str) -> str:
    """Normalize an email address for storage and lookup."""
    return email.strip().lower()


def normalize_name(value: str) -> str:
    """Normalize a person's name and reject empty or control-character input."""
    cleaned = " ".join(value.split())
    if not cleaned:
        raise ValueError("Name must not be empty")
    if len(cleaned) > 100:
        raise ValueError("Name must be at most 100 characters")
    if any(ord(character) < 32 for character in cleaned):
        raise ValueError("Name must not contain control characters")
    return cleaned


def normalize_phone(value: str) -> str:
    """Normalize a phone number to E.164 format."""
    cleaned = value.strip()
    if not _PHONE_PATTERN.fullmatch(cleaned):
        raise ValueError("Phone number must be in international format")
    digits = re.sub(r"\D", "", cleaned)
    if not 8 <= len(digits) <= 15:
        raise ValueError("Phone number must contain 8 to 15 digits")
    if digits[0] == "0":
        raise ValueError("Phone number must include a valid country code")
    return f"+{digits}"


def validate_date_of_birth(value: date | None) -> date | None:
    """Validate that a date of birth is a real, plausible calendar date."""
    if value is None:
        return None
    if value > date.today():
        raise ValueError("Date of birth must not be in the future")
    if value.year < 1900:
        raise ValueError("Date of birth is not plausible")
    return value


def is_unique_violation(exc: Exception) -> bool:
    """Return whether an exception represents a unique-constraint failure."""
    return "UNIQUE" in str(exc).upper()


async def find_user_by_email(db: Any, email: str) -> dict[str, Any] | None:
    """Fetch a user by normalized email, including authentication fields."""
    return await fetch_one(
        db,
        "SELECT id, first_name, last_name, email, phone, password_hash, "
        "date_of_birth, is_active, is_admin, email_verified_at, "
        "phone_verified_at, last_login_at, created_at, updated_at "
        "FROM users WHERE email = ?",
        (normalize_email(email),),
    )


async def get_public_user(db: Any, user_id: str) -> dict[str, Any] | None:
    """Fetch the public profile of a user."""
    return await fetch_one(
        db,
        f"SELECT {PUBLIC_USER_COLUMNS} FROM users WHERE id = ?",  # noqa: S608
        (user_id,),
    )


async def create_user(
    db: Any,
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
        db,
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


async def update_user_profile(
    db: Any,
    user_id: str,
    updates: Mapping[str, str | None],
    *,
    now: str,
) -> dict[str, Any] | None:
    """Update mutable profile fields and return the public profile."""
    unknown = set(updates) - UPDATEABLE_PROFILE_FIELDS
    if unknown:
        raise ValueError("Unsupported profile field")
    if not updates:
        return await get_public_user(db, user_id)
    fields = sorted(updates)
    assignments = ", ".join(f"{field} = ?" for field in fields)
    params: list[str | None] = [updates[field] for field in fields]
    params.extend((now, user_id))
    await execute(
        db,
        f"UPDATE users SET {assignments}, updated_at = ? WHERE id = ?",  # noqa: S608
        params,
    )
    return await get_public_user(db, user_id)


async def record_login(db: Any, user_id: str, now: str) -> None:
    """Record a successful login timestamp."""
    await execute(
        db,
        "UPDATE users SET last_login_at = ?, updated_at = ? WHERE id = ?",
        (now, now, user_id),
    )


async def delete_user(db: Any, user_id: str) -> None:
    """Delete a user and cascading authentication records."""
    await execute(db, "DELETE FROM users WHERE id = ?", (user_id,))
