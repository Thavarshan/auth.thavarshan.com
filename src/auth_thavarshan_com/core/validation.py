"""Input normalization and validation helpers.

Validation lives here instead of the route layer so that request models,
services, and administrative scripts all enforce the same rules. Functions
raise ``ValueError`` for invalid input; Pydantic converts those errors into
normal request-validation responses at the HTTP boundary.
"""

from __future__ import annotations

import re
from datetime import date

# Accept an optional leading plus sign, digits, spaces, parentheses, hyphens,
# and periods. The stricter digit-count checks happen after normalization.
_PHONE_PATTERN = re.compile(r"^\+?[0-9 ()\-\.]+$")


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


def is_unique_violation(exc: Exception) -> bool:
    """Return whether an exception represents a unique-constraint failure.

    D1 and SQLite surface constraint names differently, so the check is kept
    deliberately broad and case-insensitive.
    """
    return "UNIQUE" in str(exc).upper()
