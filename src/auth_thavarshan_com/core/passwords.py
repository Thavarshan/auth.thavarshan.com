"""Argon2id password hashing and password-strength validation.

Passwords are hashed with Argon2id using parameters that fit the Cloudflare
Worker CPU and memory budget. The dummy hash below allows login failures for
unknown accounts to spend roughly the same work as failures for known accounts.
"""

from __future__ import annotations

import string

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 128

# Argon2id settings are intentionally explicit. Tuning these values changes
# both the security margin and the CPU cost of every login and registration.
_HASHER = PasswordHasher(
    time_cost=2,
    memory_cost=19_456,
    parallelism=1,
    hash_len=32,
    salt_len=16,
)

# Used when an email address is unknown. Verifying against this hash keeps the
# failure path close in cost to a real password check and reduces timing leaks.
DUMMY_PASSWORD_HASH = (
    "$argon2id$v=19$m=19456,t=2,p=1$92+9hOITKtHm333UKMs64Q"  # noqa: S105
    "$lw5TkhER10xANg0AyyDJRAso7n88YqwW4z/jS8MjS98"
)

# A small denylist catches the most common weak passwords without shipping a
# large wordlist to every Worker instance.
_COMMON_PASSWORDS = frozenset(
    {
        "password",
        "password123",
        "password1234",
        "123456789012",
        "qwertyuiop123",
        "letmein12345",
        "welcome12345",
        "admin1234567",
        "iloveyou1234",
        "correcthorsebatterystaple",
    }
)


def hash_password(password: str) -> str:
    """Hash a password with Argon2id."""
    return _HASHER.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a password against an Argon2id hash."""
    try:
        return _HASHER.verify(password_hash, password)
    except VerificationError:
        return False


def validate_password_strength(password: str) -> str:
    """Return the password if strong enough, otherwise raise ValueError.

    The policy requires a sensible length, rejects a short denylist, and asks
    for at least three different character classes.
    """
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(
            f"Password must be at least {MIN_PASSWORD_LENGTH} characters"
        )

    if len(password) > MAX_PASSWORD_LENGTH:
        raise ValueError(
            f"Password must be at most {MAX_PASSWORD_LENGTH} characters"
        )

    if password.lower() in _COMMON_PASSWORDS:
        raise ValueError("Password is too common")

    # Count each character class at most once. Three of the four classes are
    # required, which keeps passphrases usable while blocking simple patterns.
    classes = sum(
        (
            any(character.islower() for character in password),
            any(character.isupper() for character in password),
            any(character.isdigit() for character in password),
            any(character in string.punctuation for character in password),
        )
    )

    if classes < 3:
        raise ValueError(
            "Password must contain at least three of: lowercase, "
            "uppercase, digits, symbols"
        )

    return password
