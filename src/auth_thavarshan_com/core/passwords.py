"""Password-strength policy for account workflows.

Password hashing and verification are delegated to the Argonaut service.
"""

from __future__ import annotations

import string

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 128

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
