"""Input normalization and validation helpers.

Validation lives here instead of the route layer so that request models,
services, and administrative scripts all enforce the same rules. Functions
raise ``ValueError`` for invalid input; Pydantic converts those errors into
normal request-validation responses at the HTTP boundary.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date

# Accept an optional leading plus sign, digits, spaces, parentheses, hyphens,
# and periods. The stricter digit-count checks happen after normalization.
_PHONE_PATTERN = re.compile(r"^\+?[0-9 ()\-\.]+$")

USERNAME_MIN_LENGTH = 3
USERNAME_MAX_LENGTH = 30

# Lowercase alphanumeric segments joined by single hyphens. This rejects
# leading, trailing, and consecutive hyphens as well as every other character.
_USERNAME_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_ROLE_PATTERN = re.compile(r"^[a-z][a-z0-9:_-]{0,63}$")

_NON_ALPHANUMERIC = re.compile(r"[^a-z0-9]+")

# Handles that would collide with routes, the API itself, or anything a
# consumer plausibly mounts next to public profiles (``/{username}``).
# Mirrored in migrations/0003_username.sql for the backfill.
RESERVED_USERNAMES = frozenset(
    {
        "about",
        "account",
        "accounts",
        "admin",
        "administrator",
        "api",
        "auth",
        "billing",
        "blog",
        "callback",
        "contact",
        "create",
        "dashboard",
        "delete",
        "demo",
        "developer",
        "developers",
        "docs",
        "documentation",
        "edit",
        "email",
        "explore",
        "health",
        "help",
        "home",
        "index",
        "invitation",
        "invite",
        "legal",
        "login",
        "logout",
        "mail",
        "me",
        "new",
        "news",
        "null",
        "oauth",
        "official",
        "password",
        "payment",
        "payments",
        "pricing",
        "privacy",
        "private",
        "profile",
        "public",
        "register",
        "reset",
        "root",
        "search",
        "security",
        "session",
        "sessions",
        "settings",
        "signin",
        "signup",
        "staff",
        "status",
        "support",
        "system",
        "team",
        "terms",
        "test",
        "undefined",
        "update",
        "user",
        "users",
        "v1",
        "verification",
        "verify",
        "webhook",
        "webhooks",
        "well-known",
        "www",
    }
)


def normalize_email(email: str) -> str:
    """Normalize an email address for storage and lookup."""
    return email.strip().lower()


def normalize_name(value: str) -> str:
    """Normalize a person's name and reject empty or control-character input.

    Runs of whitespace are collapsed so equivalent names share one canonical
    representation. Names are capped to keep database rows and response
    payloads predictable.
    """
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

    # Strip formatting characters after validating the original shape.
    digits = re.sub(r"\D", "", cleaned)

    if not 8 <= len(digits) <= 15:
        raise ValueError("Phone number must contain 8 to 15 digits")

    # A leading zero generally indicates a national number without a country
    # code, which cannot be represented safely as E.164.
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


def normalize_username(value: str) -> str:
    """Normalize and validate a user-supplied public username.

    Input is trimmed and lowercased, then must be 3--30 characters of
    lowercase letters, digits, and single interior hyphens, and must not be
    a reserved handle.
    """
    cleaned = value.strip().lower()

    if not USERNAME_MIN_LENGTH <= len(cleaned) <= USERNAME_MAX_LENGTH:
        raise ValueError("Username must be 3 to 30 characters")

    if not _USERNAME_PATTERN.fullmatch(cleaned):
        raise ValueError(
            "Username may only contain lowercase letters, numbers, and "
            "hyphens, and must not start or end with a hyphen"
        )

    if cleaned in RESERVED_USERNAMES:
        raise ValueError("This username is reserved")

    return cleaned


def normalize_role(value: str) -> str:
    """Normalize and validate a consumer-defined role identifier."""
    cleaned = value.strip().lower()
    if not _ROLE_PATTERN.fullmatch(cleaned):
        raise ValueError(
            "Role names must start with a letter and contain only "
            "lowercase letters, numbers, colons, underscores, or hyphens"
        )
    return cleaned


def slugify_username(value: str) -> str:
    """Return the lowercase hyphenated slug for arbitrary text.

    Accented characters are folded to ASCII and every run of other
    non-alphanumeric characters becomes a single hyphen, mirroring the slug
    generation used for Ignite usernames. Text with no alphanumeric
    characters falls back to ``"user"``.
    """
    ascii_text = (
        unicodedata.normalize("NFKD", value)
        .encode("ascii", "ignore")
        .decode("ascii")
    )
    slug = _NON_ALPHANUMERIC.sub("-", ascii_text.lower()).strip("-")
    return slug or "user"


def username_base(first_name: str, last_name: str) -> str:
    """Derive the starting username candidate from a person's name.

    The slug of ``"first last"`` is capped at the maximum username length.
    A slug shorter than the minimum length is padded with ``"-user"`` so
    generated candidates always satisfy the length rule unless the caller
    appends a numeric suffix for a collision.
    """
    slug = slugify_username(f"{first_name} {last_name}")
    slug = slug[:USERNAME_MAX_LENGTH].rstrip("-")
    if len(slug) < USERNAME_MIN_LENGTH:
        slug = f"{slug}-user"[:USERNAME_MAX_LENGTH].rstrip("-")
    return slug


def username_candidate(base: str, suffix: int) -> str:
    """Return ``base`` with a numeric collision suffix within the length cap."""
    marker = f"-{suffix}"
    return base[: USERNAME_MAX_LENGTH - len(marker)].rstrip("-") + marker


def is_unique_violation(exc: Exception) -> bool:
    """Return whether an exception represents a unique-constraint failure.

    D1 and SQLite surface constraint names differently, so the check is kept
    deliberately broad and case-insensitive.
    """
    return "UNIQUE" in str(exc).upper()
